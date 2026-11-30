"""API integration checks with SQLite and Redis/MinIO test doubles."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from redis.exceptions import ConnectionError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from main import app
from api import session as sessions
from db.base import Base
from db.session import get_db
from db.minio import get_minio
from models.gas import Gas
from models.user import User
from api.users import password_hasher


class Storage:
    async def put_object(self, *args, **kwargs):
        pass


@pytest.fixture
def env(tmp_path, monkeypatch):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'test.db'}")
    maker = async_sessionmaker(engine, expire_on_commit=False)
    redis = FakeRedis(decode_responses=True)
    monkeypatch.setattr(sessions, 'get_redis', lambda: redis)
    async def setup():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with maker() as db:
            db.add(User(id=1, username='owner', password_hash=password_hasher.hash('OwnerPass123')))
            db.add(User(id=2, username='other', password_hash=password_hasher.hash('OtherPass123')))
            await db.flush()
            db.add_all([Gas(id=10, name='Азот', creator_id=1, status='published'),
                        Gas(id=30, name='Гелий', creator_id=1, status='published')])
            await db.commit()
    asyncio.run(setup())
    async def database():
        async with maker() as db:
            yield db
    async def storage():
        return Storage()
    app.dependency_overrides[get_db] = database
    app.dependency_overrides[get_minio] = storage
    # Keep all async work (including fake Redis) on TestClient's event loop.
    with TestClient(app) as client:
        yield client, redis
    app.dependency_overrides.clear()
    asyncio.run(engine.dispose())


def login(client, username='owner', password='OwnerPass123'):
    response = client.post('/api/users/login', json={'username': username, 'password': password})
    assert response.status_code == 200, response.text
    return response


def test_guest_and_protected_routes(env):
    client, _ = env
    assert client.get('/api/gases').status_code == 200
    assert all(g['is_creator'] == 0 for g in client.get('/api/gases').json())
    feed = client.get('/api/gases/feed').json()
    assert feed['id'] == 10 and feed['likes'] == 0 and feed['is_liked'] == 0
    assert 'gas' not in feed and 'is_deleted' not in feed
    for method, path in [('get','/api/gases/draft'), ('post','/api/gases/draft'),
                         ('put','/api/gases/10/publish'),('delete','/api/gases/10'),
                         ('post','/api/gases/10/like?liked=1'),('post','/api/users/logout'),
                         ('post','/publish/10'),('post','/delete/10'),
                         ('post','/like/10'),('post','/add/')]:
        assert getattr(client,method)(path).status_code == 401, path


def test_register_login_logout_and_expiry(env):
    client, redis = env
    payload = {'username':'new_user','password':'NewPassword123'}
    assert client.post('/api/users/register', json=payload).status_code == 201
    assert client.post('/api/users/register', json=payload).status_code == 409
    assert client.post('/api/users/login', json={**payload,'password':'Incorrect123'}).status_code == 401
    result = client.post('/api/users/login', json=payload)
    assert result.status_code == 200
    assert 'password' not in result.text
    cookie = result.headers['set-cookie']
    assert 'HttpOnly' in cookie and 'SameSite=lax' in cookie and 'Max-Age=3600' in cookie
    token = client.cookies.get('gas_session')
    # TestClient exposes its portal for same-loop Redis assertions.
    assert client.portal.call(redis.ttl, f'session:{token}') > 0
    assert 'new_user' in client.portal.call(redis.get, f'session:{token}')
    assert client.post('/api/users/logout').status_code == 200
    assert client.portal.call(redis.get, f'session:{token}') is None
    client.cookies.set('gas_session', token)
    assert client.get('/api/gases/draft').status_code == 401
    client.cookies.clear()
    login(client)
    token = client.cookies.get('gas_session')
    client.portal.call(redis.expire, f'session:{token}', 0)
    assert client.get('/api/gases/draft').status_code == 401
    assert client.get('/api/gases').status_code == 200


def test_full_creator_scenario_and_ownership(env):
    client, _ = env
    login(client)
    assert all(g['is_creator'] == 1 for g in client.get('/api/gases').json())
    response = client.post('/api/gases/draft', data={'name':'Аргон','molar_mass':'39.948'},
                           files={'image':('test.jpg',b'image','image/jpeg'),
                                  'video':('test.mp4',b'video','video/mp4')})
    assert response.status_code == 201, response.text
    gas = response.json()
    assert gas['creator_id'] == 1 and gas['status'] == 'draft'
    assert client.get('/api/gases/draft').json()['id'] == gas['id']
    client.cookies.clear()
    login(client, 'other', 'OtherPass123')
    assert client.put(f"/api/gases/{gas['id']}/publish").status_code == 404
    assert client.delete('/api/gases/10').status_code == 404
    assert client.post('/delete/10').status_code == 404
    assert client.post(f"/publish/{gas['id']}").status_code == 404
    client.cookies.clear()
    login(client)
    published = client.put(f"/api/gases/{gas['id']}/publish")
    assert published.status_code == 200 and published.json()['published_at']
    assert client.put(f"/api/gases/{gas['id']}/publish").status_code == 404
    assert client.get('/api/gases/feed?gas_id=10&next=true').json()['id'] == 30
    assert client.post('/api/gases/10/like?liked=1').status_code == 204
    assert client.get('/api/gases/feed?gas_id=10').json()['is_liked'] == 1
    assert client.post('/api/gases/10/like?liked=0').status_code == 204
    assert client.delete(f"/api/gases/{gas['id']}").status_code == 204
    assert gas['id'] not in [g['id'] for g in client.get('/api/gases').json()]


def test_redis_failure_and_rotation(env, monkeypatch):
    client, redis = env
    login(client)
    first = client.cookies.get('gas_session')
    login(client)
    assert first != client.cookies.get('gas_session')
    assert client.portal.call(redis.get, f'session:{first}') is None
    async def failed(*args, **kwargs):
        raise ConnectionError('test outage')
    monkeypatch.setattr(redis,'get', failed)
    assert client.get('/api/gases/draft').status_code == 503
    client.cookies.clear()
    assert client.get('/api/gases').status_code == 200


def test_openapi(env):
    client, _ = env
    schema = client.get('/openapi.json').json()
    assert schema['components']['securitySchemes']['CookieSession']['in'] == 'cookie'
    assert schema['paths']['/api/gases/{gas_id}/publish']['put']['security']
    assert schema['info']['version'] == '4.0.0'
    assert sum(len(methods) for methods in schema['paths'].values()) == 10


def test_gas_attributes_on_publication_and_feed(env):
    client, _ = env
    assert client.get('/api/gases/feed?gas_id=10').json()['attributes'] == []


def test_html_addition_and_status_deletion(env):
    client, _ = env
    login(client)
    page = client.get('/add/')
    assert 'Далее</button>' in page.text and 'name="description"' not in page.text
    step = client.post('/add/', data={'name': 'Неон'}, follow_redirects=False)
    assert step.status_code == 303 and step.headers['location'] == '/add/'
    assert 'Опубликовать</button>' in client.get('/add/').text
    draft = client.get('/api/gases/draft').json()
    assert draft['description'] is None and draft['status'] == 'draft'
    path = f"/publish/{draft['id']}"
    assert client.post(path).status_code == 422
    published = client.post(path, data={'description': 'Благородный газ', 'molar_mass': 20.18, 'density': .9002}, follow_redirects=False)
    assert published.status_code == 303
    query = f"/api/gases/feed?gas_id={draft['id']}"
    assert client.get(query).json()['status'] == 'published'
    assert client.post(f"/delete/{draft['id']}", follow_redirects=False).status_code == 303
    assert client.get(query).status_code == 404
    assert client.get(f"/feed/{draft['id']}").status_code == 404
    login(client)
    draft = client.post(
        '/api/gases/draft',
        data={'name': 'Аргон'},
        files={'image': ('argon.jpg', b'image', 'image/jpeg'),
               'video': ('argon.mp4', b'video', 'video/mp4')},
    )
    assert draft.status_code == 201, draft.text
    gas_id = draft.json()['id']
    publish_url = f'/api/gases/{gas_id}/publish'
    attribute = {'name': 'Химическая группа', 'value': 'Благородный газ'}
    duplicate = {'name': ' Химическая группа ', 'value': 'Другое значение'}
    assert client.put(publish_url, json={'attributes': [attribute, duplicate]}).status_code == 422
    assert client.get('/api/gases/draft').json()['id'] == gas_id
    assert client.put(publish_url, json={'attributes': [attribute]}).status_code == 200
    client.cookies.clear()
    assert client.get(f'/api/gases/feed?gas_id={gas_id}').json()['attributes'] == [attribute]
    page = client.get(f'/feed/{gas_id}')
    assert page.status_code == 200, page.text
    assert attribute['name'] in page.text
    assert attribute['value'] in page.text
    assert client.get('/api/gases/feed?gas_id=10').json()['attributes'] == []
