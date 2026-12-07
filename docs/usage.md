# Using Lead Desk

Lead Desk runs in your browser through a Python server on your computer. Search one business type in one city, review the results, and download them as CSV.

## Install and start

You need Python 3.12 or newer and a current browser with JavaScript enabled. There are no third-party Python packages to install. With Git installed:

```sh
git clone https://github.com/Jatintanwar999/lead-desk-search.git
cd lead-desk-search
```

You can also download and extract the repository ZIP from GitHub, then open a terminal in the extracted folder.

On Windows, check your Python version and start the server:

```powershell
py -3 --version
py -3 -B web_app.py
```

If `py` is unavailable, use `python --version` and `python -B web_app.py`. The `Start Lead Desk.bat` launcher tries those commands in that order.

On macOS or Linux:

```sh
python3 --version
python3 -B web_app.py
```

Open <http://127.0.0.1:8767> and keep the terminal running. Press `Ctrl+C` in the terminal to stop the server. It binds to `127.0.0.1` and has no authentication for public hosting; keep it on your own computer.

If port 8767 is already in use, choose another port:

```sh
python3 -B web_app.py --port 8768
```

Use your platform's Python command and open the address printed in the terminal.

## Try a search

1. Enter a **Business type** and **City**, each between 2 and 120 characters.
2. Choose **1–25** under **Leads to export**.
3. Keep **Fictional demo** selected to try the workflow without credentials or provider requests.
4. Select **Preview search** to check the search phrase, city, count, and data source.
5. Select **Load demo results**, review the table, and select **Download CSV**.

![Search preview showing the phrase, city, result count, and data source](images/preview.png)

The demo generates fictional businesses, addresses, ratings, and review counts. Phone numbers are blank, and website domains end in `.example`. These are sample records, not discovered leads.

Preview makes no provider request in either mode. It does not validate your provider configuration or render the provider input template. Changing a search field clears the displayed preview.

## Connect your provider

Live searches require your own Apify account, token, and chosen actor. Select an actor whose input can accept your search and result count, and whose dataset returns the business fields described below.

Copy the example configuration in the project folder. On Windows PowerShell:

```powershell
Copy-Item apify_config.example.json apify_config.local.json
```

On macOS or Linux:

```sh
cp apify_config.example.json apify_config.local.json
```

Open `apify_config.local.json` in a text editor and fill in:

| Setting | What to enter |
| --- | --- |
| `api_token` | Your Apify API token. |
| `actor_id` | Your selected actor's ID or `owner/name` identifier. |
| `input_template` | A JSON object using that actor's documented input field names and the placeholders below. |

The example starts empty intentionally. There is no default actor or universal actor input schema.

### Input placeholders

Placeholders work inside string values, including values nested in objects and arrays. Object keys remain unchanged.

| Placeholder | Rendered value |
| --- | --- |
| `{{query}}` | The entered business type. |
| `{{city}}` | The entered city. |
| `{{search}}` | The phrase `business type in city`. |
| `{{limit}}` | The requested count. A whole value of `"{{limit}}"` becomes a JSON integer; inside a longer string it becomes text. |

Every template must contain `{{limit}}` and either `{{search}}` or both `{{query}}` and `{{city}}`. Unknown placeholders are rejected. Nesting is limited to 12 levels.

This generic example illustrates substitution only. **Its field names are invented; it is not a runnable input schema for an actor.** Replace them with the actual fields and value types your selected actor requires:

```json
{
  "api_token": "YOUR_TOKEN",
  "actor_id": "YOUR_ACTOR_ID",
  "input_template": {
    "your_search_field": ["{{search}}"],
    "your_limit_field": "{{limit}}"
  }
}
```

For example, a query of `Coffee shops`, city of `Austin`, and count of `10` render those input values as `["Coffee shops in Austin"]` and the integer `10`. Follow your actor's documentation for additional required fields and for how it applies limits.

Nonempty `APIFY_API_TOKEN` and `APIFY_ACTOR_ID` environment variables override their corresponding file values. The input template still comes from `apify_config.local.json`. Set environment variables in the terminal that starts the server, then restart it. The local configuration is ignored by Git; keep it and any tokens out of commits and screenshots.

Choose **Live search** in the dashboard, check the preview, then select **Run live search**. Keep the page open while it runs. Only one search can run at a time.

### Provider costs and interruptions

Live mode starts a provider run and can incur charges. The client requests a 120-second provider timeout and `maxTotalChargeUsd=1`, then polls for completion. It attempts to abort an unfinished run if polling fails or the local wait expires.

The requested timeout, charge cap, and 25-result limit are **not an absolute billing guarantee**. Check your actor's pricing, input schema, and support for charge limits. The output cap limits rows returned to the dashboard; it does not establish the actor's workload. A network failure can leave the result of a start request unknown. Check your provider console before retrying or restarting an interrupted search.

## Results and CSV

![Fictional business results and the CSV download button](images/results.png)

The provider dataset must be a JSON array of business objects. Lead Desk reads these fields:

| CSV column | Provider fields |
| --- | --- |
| `name` | `name`, falling back to `title` when empty. Required for a row to appear. |
| `phone` | `phone`, falling back to `phoneUnformatted` when empty. |
| `website` | `website`; valid HTTP/HTTPS links are shown. |
| `address` | `address`. |
| `rating` | `rating`, or `totalScore` when the `rating` key is absent. Must be a number from 0 to 5. |
| `reviews` | `reviews`, or `reviewsCount` when the `reviews` key is absent. Must be a nonnegative whole number. |

Missing or invalid optional fields remain blank. Closed businesses and duplicate rows within the current response are skipped, so a live search may return fewer rows than requested.

CSV downloads use UTF-8 with a byte-order mark for spreadsheet compatibility. Cells that could be interpreted as spreadsheet formulas receive a leading apostrophe, including phone numbers starting with `+`; some CSV readers display that apostrophe literally.

The server keeps only the latest export in memory. Starting another search invalidates its download link, even if the new search fails; stopping the server clears it. Download your CSV before starting another search. Browser reloads clear the visible table, and there is no saved search history.

## Troubleshooting

| Message or symptom | What to check |
| --- | --- |
| Python command is not found | Install Python 3.12 or newer, reopen the terminal, and use `py -3`, `python`, or `python3` as appropriate. |
| Browser cannot reach the dashboard | Keep the server running and use the printed `http://127.0.0.1:PORT` address. |
| `Set your own APIFY_API_TOKEN...` | Add a nonempty token to the local file or environment. Tokens cannot contain whitespace. |
| `Set your own valid APIFY_ACTOR_ID...` | Supply an actor ID or `owner/name`, not an actor page URL. |
| `The local provider configuration is not valid JSON.` | Check quotes and commas; JSON does not permit comments. The file must be at most 64 KiB. |
| `Add your selected provider's input_template...` | Supply a nonempty JSON object using your actor's schema. |
| `The input template must include...` | Include `{{limit}}` and either `{{search}}` or both `{{query}}` and `{{city}}`. |
| `Provider request failed (HTTP ...)` | Check the token, actor access, input, and provider console. Upstream error details are not displayed in the dashboard. |
| `The search timed out.` or `Could not reach the provider.` | Check the provider console for a running or completed job before retrying. |
| `A search is already running.` | Wait for the existing request to finish, including requests in other tabs. |
| `Run a search to create a new CSV download.` | The link has expired or the server restarted. Run another search only after checking any interrupted provider run. |
| Blank results or missing columns | Verify the dataset field names above. Records without a name, closed businesses, and duplicates are excluded. |

## Run the checks

From the project folder, using your platform's Python command:

```sh
python -B -m unittest discover -v
```

The suite uses temporary files, a local HTTP server, and mocked provider responses. It checks validation, preview/demo behavior, CSV exports, provider handling, and local request boundaries without paid requests. It does not validate your real actor or account.
