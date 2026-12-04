import os
from pathlib import Path
from babel.dates import get_day_names, get_month_names
from flask import request, send_file
from market_overview import install as install_market_overview

SECRET_KEY = os.environ['SUPERSET_SECRET_KEY']
SQLALCHEMY_DATABASE_URI = os.environ['SUPERSET_DATABASE_URI']
WTF_CSRF_ENABLED = True
TALISMAN_ENABLED = False  # Access is restricted to the private Tailscale network.
ENABLE_PROXY_FIX = True
SUPERSET_WEBSERVER_TIMEOUT = 120
BABEL_DEFAULT_LOCALE = 'ru'
# Keep English available: existing Superset sessions may still select it.
LANGUAGES = {
    'ru': {'flag': 'ru', 'name': 'Русский'},
    'en': {'flag': 'us', 'name': 'English'},
}


def FLASK_APP_MUTATOR(app):
    install_market_overview(app)
    # The login page needs language strings before a user has a session.
    @app.before_request
    def login_language_pack():
        if request.method in {'GET', 'HEAD'} and request.path == '/superset/language_pack/ru/':
            path = Path('/app/superset/translations/ru/LC_MESSAGES/messages.json')
            return send_file(path, mimetype='application/json', max_age=3600)

def locale_values(names, order):
    return [names[index].capitalize() for index in order]


D3_TIME_FORMAT = {
    'dateTime': '%A, %d %B %Y г. %X',
    'date': '%d.%m.%Y',
    'time': '%H:%M:%S',
    'periods': ['AM', 'PM'],
    'days': locale_values(get_day_names('wide', locale='ru'), [6, 0, 1, 2, 3, 4, 5]),
    'shortDays': locale_values(get_day_names('abbreviated', locale='ru'), [6, 0, 1, 2, 3, 4, 5]),
    'months': locale_values(get_month_names('wide', context='stand-alone', locale='ru'), range(1, 13)),
    'shortMonths': locale_values(get_month_names('abbreviated', context='stand-alone', locale='ru'), range(1, 13)),
}
