import os
from pathlib import Path


def php_string(value):
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def generate_config():
    required = ('FTP_SERVER', 'FTP_USERNAME', 'FTP_PASSWORD')
    missing = [name for name in required if not os.environ.get(name, '').strip()]
    if missing:
        raise SystemExit('未設定のSecrets: ' + ', '.join(missing))

    admins = [value.strip() for value in (os.environ.get('ADMIN_STUDENT_NUMBERS') or '0000000').split(',') if value.strip()]
    if not admins or any(len(value) > 50 for value in admins):
        raise SystemExit('ADMIN_STUDENT_NUMBERS に本番用管理者IDを設定してください')

    lines = ['<?php', 'const ADMIN_STUDENT_NUMBERS = [' + ', '.join(map(php_string, admins)) + '];']
    settings = {
        'DB_HOST': os.environ.get('DB_HOST') or 'localhost',
        'DB_NAME': os.environ.get('DB_NAME') or os.environ['FTP_USERNAME'],
        'DB_USER': os.environ.get('DB_USER') or os.environ['FTP_USERNAME'],
        'DB_PASS': (os.environ.get('DB_PASS') or '').strip() or os.environ['FTP_PASSWORD'],
    }
    for name, value in settings.items():
        lines.append(f"define('{name}', {php_string(value)});")
    lines.append("define('OLAB_ENV', 'production');")
    destination = Path('src/config.php')
    with destination.open('x', encoding='utf-8') as config:
        config.write('\n'.join(lines) + '\n')
    destination.chmod(0o600)


if __name__ == '__main__':
    generate_config()
