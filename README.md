# Lead Desk

A local workspace for finding business leads by city and business type. Preview a search, review up to 25 results, and download a CSV with business names, phone numbers, websites, addresses, ratings, and review counts.

![Lead Desk workspace with search controls and preview panels](docs/images/workspace.png)

## Run locally

Install **Python 3.12 or newer** and Git, then clone the project:

```sh
git clone https://github.com/Jatintanwar999/lead-desk-search.git
cd lead-desk-search
```

On Windows, double-click `Start Lead Desk.bat` or run:

```powershell
py -3 -B web_app.py
```

On macOS or Linux:

```sh
python3 -B web_app.py
```

Open <http://127.0.0.1:8767>. Choose **Fictional demo**, enter a business type and city, and select **Load demo results**. The demo needs no credentials and makes no provider requests. The application uses only Python's standard library, so there are no packages to install.

The server runs locally on your computer. See the [usage guide](docs/usage.md) for search previews, exports, platform setup, and troubleshooting.

## Live searches

Connect your own Apify token, actor, and input template using the [provider setup guide](docs/usage.md#connect-your-provider). No actor is configured by default. Live searches can incur provider charges; the result limit is not a billing guarantee.

## Tests

```sh
python -B -m unittest discover -v
```

Use `py -3` on Windows or `python3` on macOS/Linux if that is your Python command. Tests use fixtures and mocked provider responses; they make no paid requests.

## License

[MIT](LICENSE).

## Premium version

For the premium version, contact the [owner](https://github.com/Jatintanwar999).
