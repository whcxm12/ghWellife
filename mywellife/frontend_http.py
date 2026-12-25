"""Bounded JSON transport shared by same-origin frontend adapters."""
import gzip
import json
import re


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON field')
        result[key] = value
    return result


def _accepts_gzip(headers):
    for field in headers.get_all('Accept-Encoding', []):
        for item in field.lower().split(','):
            match = re.fullmatch(r'gzip(?:\s*;\s*q=(0(?:\.\d{0,3})?|1(?:\.0{0,3})?))?', item.strip())
            if match:
                return float(match[1] or '1') > 0
    return False


def send_json(handler, data, status=200, cookies=(), include_body=True, *, allow_gzip=False):
    body = json.dumps(data, ensure_ascii=False).encode('utf-8')
    handler.send_response(status)
    if allow_gzip:
        handler.send_header('Vary', 'Accept-Encoding')
        if len(body) >= 4096 and _accepts_gzip(handler.headers):
            body = gzip.compress(body, compresslevel=5, mtime=0)
            handler.send_header('Content-Encoding', 'gzip')
    handler.send_header('Content-Type', 'application/json; charset=utf-8')
    handler.send_header('Content-Length', str(len(body)))
    handler.send_header('Cache-Control', 'no-store')
    for cookie in cookies:
        handler.send_header('Set-Cookie', cookie)
    handler.send_security_headers()
    handler.end_headers()
    if include_body:
        handler.wfile.write(body)


def read_json(handler, *, size_status=400, size_error='请求内容或长度无效。',
              content_error='请求必须使用 JSON。', invalid_error='请求内容或长度无效。'):
    try:
        size = int(handler.headers.get('Content-Length', '0'))
        if size <= 0 or size > 65536:
            send_json(handler, {'error': size_error}, size_status)
            return None
        if handler.headers.get_content_type() != 'application/json':
            send_json(handler, {'error': content_error}, 415)
            return None
        value = json.loads(handler.rfile.read(size).decode('utf-8'), object_pairs_hook=unique_object)
        if not isinstance(value, dict):
            raise ValueError('Object required')
        pending = [(value, 0)]
        while pending:
            item, depth = pending.pop()
            if depth > 64:
                raise ValueError('JSON nesting too deep')
            if isinstance(item, dict):
                pending.extend((child, depth + 1) for child in item.values())
            elif isinstance(item, list):
                pending.extend((child, depth + 1) for child in item)
        # Escaped lone surrogates are accepted by json.loads, but cannot cross UTF-8 HTTP.
        json.dumps(value, ensure_ascii=False).encode('utf-8')
        return value
    except (ValueError, UnicodeError, OverflowError, RecursionError):
        send_json(handler, {'error': invalid_error}, 400)
        return None
