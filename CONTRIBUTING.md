# Contributing

Thanks for helping. Every change goes through a pull request and is looked at before it goes in.

```bash
git clone https://github.com/<you>/jarvis.git && cd jarvis
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt pytest
python setup.py && python server/jarvis_server.py
```

Before you open one:

```bash
python -m pytest -q tests                # a pretend home: nothing leaves your computer
python -m pytest -q voice/tests          # needs voice/requirements.txt and python voice/get_models.py
python -m pytest -q apps/desktop/tests
python tools/check_private.py            # no keys, addresses or names
```

What matters here:

- **Nothing personal.** No real addresses, names, entity ids or keys. Examples use `192.168.1.x`, `example.com`, Alice and Bob.
- **Everything is optional.** A new part stays off until its settings are filled in, and nothing breaks without it. Put new settings in `.env.example` with a few words.
- **No machine by its model.** Use `cfg.DEVICES` and `cfg.pc(tier)`, and the name its owner gave it.
- **New addresses need a login.** `test_every_route_needs_a_login` fails if one doesn't.
- **What is read is never an order.** Don't loosen the phone's rules, the PC helper's list, or the question before something is sent.
- **Pages load nothing from elsewhere.** No CDNs, fonts or trackers.
- One thing at a time, and say how you tried it. Windows and macOS testers are very welcome.

Problems and ideas go in an issue, with your system, what you expected, what happened, and the log without secrets.
Security problems go through the **Security** tab instead. What you contribute falls under the [MIT licence](LICENSE).
