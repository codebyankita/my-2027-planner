# My 2027 Planner

A private planner that works on phone and computer: timed days, scores, reports, big news and speaking practice.
Static website on GitHub Pages. Data is in Google Firebase (free Spark plan) and only the signed-in owner can read it.

- `index.html` is the whole planner. `cloud.js` handles sign in and sync. `lessons.json` has the grammar lessons and `english.json` has the 6-week C1 course.
- `news/` collects the news once a day and writes it to `news-data/`.
- `Publish My Planner.command` sends changes to the website (double-click on a Mac).
- `setup/` has the database rules and the daily news file.

This repository is public, so no personal plan, password or secret key belongs in it.
