import http.cookiejar
import json
import threading
import unittest
import urllib.request
import urllib.error
from mywellife.app import Account, create_server

class FrontendHTTPTests(unittest.TestCase):
    def setUp(self):
        self.server = create_server(port=0, base_path='/nested/life/', account=Account('demo', 'fictional-test-password'))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f'http://127.0.0.1:{self.server.server_port}/nested/life/'
        self.cookies = http.cookiejar.CookieJar()
        self.client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cookies))
    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join()
    def request(self, path, data=None):
        req = urllib.request.Request(self.base + path, data=json.dumps(data).encode() if data is not None else None, headers={'Content-Type':'application/json'})
        try: response = self.client.open(req)
        except urllib.error.HTTPError as error: response = error
        result = response.status, response.headers, response.read()
        response.close()
        return result
    def test_session_login_logout_and_csrf(self):
        status, headers, body = self.request('api/session')
        self.assertEqual(status, 200)
        session = json.loads(body)
        self.assertFalse(session['authenticated'])
        self.assertEqual(session['navigation'], [])
        self.assertIn('HttpOnly', headers['Set-Cookie'])
        self.assertEqual(self.request('api/login', {'username':'demo','password':'fictional-test-password'})[0], 403)
        credentials = {'username':'demo','password':'wrong','csrf_token':session['csrf_token']}
        self.assertEqual(self.request('api/login', credentials)[0], 401)
        credentials['password'] = 'fictional-test-password'
        self.assertEqual(self.request('api/login', credentials)[0], 200)
        session = json.loads(self.request('api/session')[2])
        self.assertTrue(session['authenticated'])
        self.assertTrue(session['navigation'])
        self.assertEqual(self.request('api/logout', {'csrf_token':session['csrf_token']})[0], 200)
        self.assertFalse(json.loads(self.request('api/session')[2])['authenticated'])

    def test_retired_forms_only_offer_navigation_to_the_current_app(self):
        status, _, body = self.request('tasks/3/status/', {'status': 'done'})
        self.assertEqual(status, 410)
        self.assertIn(b'href="/nested/life/app/tasks/3/"', body)
        self.assertNotIn(b'<form', body)
        self.assertEqual(self.request('static/frontend-result.css')[0], 200)
        self.assertEqual(self.request('static/app.css')[0], 404)
        self.assertEqual(self.request('static/tasks.html')[0], 404)

    def test_built_entry_refresh_assets_and_traversal(self):
        import re
        status, headers, body = self.request('app/daily-plan/')
        self.assertEqual(status, 200)
        self.assertIn(b'<div id="app">', body)
        scripts = re.findall(rb'src="([^"]+\.js)"', body)
        self.assertTrue(scripts)
        self.assertTrue(scripts[0].startswith(b'/nested/life/app/assets/'))
        response = self.client.open('http://127.0.0.1:' + str(self.server.server_port) + scripts[0].decode())
        self.assertEqual(response.status, 200)
        self.assertIn('javascript', response.headers['Content-Type'])
        response.close()
        self.assertEqual(self.request('app/assets/../index.html')[0], 404)
        self.assertEqual(self.request('app/assets/missing.js')[0], 404)
        self.assertNotIn('unsafe-eval', headers['Content-Security-Policy'])

if __name__ == '__main__': unittest.main()
