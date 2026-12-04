import json
from pathlib import Path

from babel.messages.mofile import write_mo
from babel.messages.pofile import read_po

directory = Path('/app/superset/translations/ru/LC_MESSAGES')
with (directory / 'messages.po').open('rb') as source:
    catalog = read_po(source, locale='ru')

# Some upstream translations have placeholders that do not match the source.
# Leave those messages on the original text to avoid interpolation failures.
for message, errors in catalog.check():
    message.string = None
    print(f'Пропущена несовместимая строка словаря {message.lineno}: {errors[0]}')

with (directory / 'messages.mo').open('wb') as output:
    write_mo(output, catalog)

entries = {'': {'domain': 'superset', 'lang': 'ru', 'plural_forms': catalog.plural_forms}}
for message in catalog:
    if not message.id or not message.string or message.fuzzy:
        continue
    key = message.id[0] if isinstance(message.id, tuple) else message.id
    if message.context:
        key = f'{message.context}\x04{key}'
    entries[key] = list(message.string) if isinstance(message.string, tuple) else [message.string]

entries.update({
    'Login': ['Вход'], 'Sign in': ['Войти'], 'Sign In': ['Войти'],
    'Log in': ['Войти'], 'Log In': ['Войти'], 'Username': ['Имя пользователя'],
    'Password': ['Пароль'], 'Forgot password?': ['Забыли пароль?'],
    'Enter your username': ['Введите имя пользователя'], 'Enter your password': ['Введите пароль'],
})
(directory / 'messages.json').write_text(
    json.dumps({'domain': 'superset', 'locale_data': {'superset': entries}}, ensure_ascii=False),
    encoding='utf-8',
)
