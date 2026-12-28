# Privacy

- There are no accounts, and the app asks for no name, address or meter number.
- On the public site, records are saved in the visitor's own browser (localStorage), together with the tariff and household answers. The browser sends them to the server when the page opens, and the server holds them in memory while the page is in use. The app does not write them to disk on the server, log them or send them elsewhere.
- *Remember my records on this device* in the sidebar turns this off and erases the saved copy. The choice is remembered. Turn it off on a shared computer, because anyone using the same browser profile can see the records.
- *Remove all records* also erases the saved copy. Example data is never saved.
- Results are kept in the same session, not in a cache shared between visitors.
- Streamlit's usage statistics are turned off, and the typeface is served by the app itself.
- The two public copies run on Streamlit Community Cloud and Render, which handle network traffic under their own privacy policies.
- When run locally with `AQUAWATCH_DB_PATH` set, records are saved to that file on your computer. Database files and `data/personal/` are excluded from Git.

Water records can reveal when a home is empty, so treat downloaded files with care.
