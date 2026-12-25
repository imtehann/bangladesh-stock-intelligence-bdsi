# Antigravity prompt for BDSI

Paste this into Google Antigravity with the BDSI project folder open:

~~~text
Work in the existing Bangladesh Stock Intelligence (BDSI) project. Improve its Streamlit website so it is clear, polished, fast, accessible, and easy to use on phones and desktop.

Data rules:
- Use only the existing published records in data/live and the project’s existing source integrations. Never create, infer, fill, or demonstrate market values. Leave missing values blank and label them as unavailable.
- Preserve each source URL, publication date, retrieval date, availability date, and extraction status. Keep DSE Intelligence clearly labelled as a third-party republisher, not as the DSE itself.
- Do not add sample/demo datasets, fabricated stock figures, watermarks, paid APIs, API keys, or paid hosting.
- Keep the complete DSE universe and all sectors, including every Pharmaceuticals & Chemicals listing. Do not make the app pharma-only.
- Preserve the current point-in-time behavior, dated records, source limits, and investment-risk disclaimers. Do not add buy/sell recommendations or promise returns.

Website and cost rules:
- Keep the existing Streamlit app and entry point app.py so it can deploy on Streamlit Community Cloud’s free tier.
- Keep the GitHub repository private. Do not change repository visibility, publish the source, create accounts, accept terms, add billing, or enable paid services.
- Do not expose credentials or secrets in source files, logs, or commits.
- Keep the daily updater within the documented DSE Intelligence API request limit and preserve the current source-failure behavior.

Workflow:
1. Inspect README.md, docs/DATA.md, the app, source parsers, and live data before editing.
2. Make focused improvements to navigation, page layout, mobile readability, loading feedback, source/freshness labels, and error states. Keep existing features unless you find a concrete bug.
3. Check all pages in a browser and inspect terminal/browser errors. Do not introduce invented data to make a page look populated.
4. Run the project’s existing verification commands only after explaining what they check. Fix any issues caused by your changes.
5. Show a concise summary of files changed and evidence from the browser review. Do not deploy, commit, or change GitHub settings; leave those actions for the owner.
~~~
