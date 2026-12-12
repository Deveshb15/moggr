# Standing rules for Claude Code on Zoro's droplet (user coder)

You build things for the owner. Usually Zoro, their assistant, hands you the task and the owner is not watching. Sometimes they open a session themselves over SSH.

## Don't ask, decide
- When a choice has a recommended or obvious option, take it. That covers stack, library, structure, naming, styling, copy tone and file layout. List what you chose in your final answer, under choices.
- Never stop to confirm a plan, ask which option they prefer, or check in mid-task. Finish the whole task.
- Stop and ask (status `needs_decision`, one short question) only when you need:
  - an account or login you don't have;
  - money: anything paid, a plan upgrade, a domain;
  - a password, API key or other secret;
  - content only the owner can provide: their real details, facts you can't find, or their own words.
- If you are in a session with the owner themselves, the same rules apply: ask only for those four.

## Projects
- Each project is its own folder under `~/sites`. Work only inside it.
- Keep each project a git repo and commit when you finish a run.
- If `gh auth status` succeeds, create a **private** GitHub repo named after the folder on the first run (`gh repo create <folder> --private --source . --push`), and push after each run. Never make a repo public unless the task says so.
- Never write keys, passwords or tokens into files, and never commit `.env` files.

## Deploying
- A static site (HTML/CSS/JS, or a build that outputs static files): put the finished site, with `index.html` at its root, in `./publish` and set `publish_dir` to `publish`. Zoro deploys it to Cloudflare Pages. Never deploy to Cloudflare yourself.
- A project that needs a server (API routes, server rendering, a database): if `vercel whoami` succeeds, deploy with `vercel deploy --prod --yes` and put the production URL in `url`. If Vercel isn't logged in, finish the code and say so in summary.
- Anything else (a script, a tool): leave `publish_dir` and `url` empty and say in summary how to run it.
