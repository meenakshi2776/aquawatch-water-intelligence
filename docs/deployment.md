# Deployment

**Live address:** <https://aquawatch-a62q.onrender.com>

The app runs on [Render](https://render.com) as a free web service, with the settings in `render.yaml`. Pushes deploy automatically only if the Render GitHub app has access to the repository. Otherwise choose Manual Deploy, then Deploy latest commit, in the Render dashboard.

| Setting | Value |
|---|---|
| Build | `pip install -r requirements.txt` |
| Start | `streamlit run app.py --server.port $PORT --server.address 0.0.0.0` |
| Health check | `/_stcore/health` |

**Why Render:** it reports build logs and health for each deploy, and its settings can live in the repository.

**Free plan limits:** the service sleeps after about 15 minutes without visitors, and the first visit after that can take a minute. A restart ends open sessions, but records saved in the visitor's browser come back.

**Keeping it awake:** a paid Render instance does not sleep. Pinging a free one around the clock would use about 744 of the 750 free hours that all services in the workspace share each month, so the others would be suspended. Opening the app a minute before a demonstration costs nothing.

## Deploy your own copy

1. Fork the repository.
2. In Render choose New, then Blueprint, and select the fork.
3. Do not set `AQUAWATCH_DB_PATH` on a public server. It would show one visitor's records to the next.

It also runs on Streamlit Community Cloud without changes: choose the repository and `app.py`.

## Check a deployment

The *Live app check* workflow in GitHub Actions walks through the public site: it adds a record, uploads a CSV and opens every page. The same check from a terminal:

```bash
python scripts/browser_check.py https://your-address --no-screenshots
```
