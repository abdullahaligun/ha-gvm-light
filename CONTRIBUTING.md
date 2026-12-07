# Contributing

Thanks for helping. Issues and pull requests are welcome.

## Branches

Open pull requests against `dev`. Changes move `dev` to `qa` to `prod` through pull requests.

## Adding a language

The integration is available in English and Turkish. Adding another language is only a text file, no code:

1. Copy `custom_components/gvm_light/translations/en.json` to `custom_components/gvm_light/translations/<code>.json`. Use the language code Home Assistant uses, for example `de`, `fr`, `es` or `pt-BR`.
2. Translate the **values** only. Do not change the keys (the text on the left of each colon), and keep any `{placeholder}` exactly as it is.
3. Run the checks (see below). They compare your file with the English one and tell you which keys are missing or extra.
4. Open a pull request.

Do not edit `strings.json` for a new language. It is the English source, and `translations/en.json` must stay identical to it.

## Running the checks

```
python -m unittest discover -s tests
```

The tests need no Home Assistant installation. Pull requests also run Home Assistant's `hassfest` and the HACS validation.

## Lights

To report that your light works (or does not), open an issue with the model, the device type you used, and what you tried. Please do not post Bluetooth addresses or other identifying details.
