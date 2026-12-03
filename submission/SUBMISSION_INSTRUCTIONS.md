# Submission instructions: support desk application

**Submit:** one GitHub repository link.
Tag the version you submit, for example `v1.0`.

> **Never upload your real `.env`.** The same goes for API keys, app passwords, `PRIVACY_KEY`, certificate keys,
> database dumps and real people's data.

## Repository layout

```
your-repo/
  README.md
  LICENSE
  requirements.txt
  .env.example
  .gitignore
  backend/
  frontend/
  evaluation/
  docs/
    ARCHITECTURE.md        or a section in README.md
    EVAL_REPORT.md
    screenshots/
      login.png
      customer.png
      staff.png
```

## What the repository must contain

### 1. Application information

A `README.md` that a stranger can understand. It links to every item below.

### 2. Objective, functions, tech stack and versions

| Part | Include |
|---|---|
| Objective | The problem, who uses it, and what a good result looks like |
| Functions | What a customer can do and what staff can do |
| Limits | What the application does not do |
| Tech stack | A table with each tool, **its exact version** and what it is used for |

Cover Python, the web framework, LangGraph, LangChain, the model library, the database and the security libraries.

### 3. Complete setup instructions

Someone with a clean computer must be able to run the application using only your README.

- [ ] What to install first (Python, PostgreSQL), with versions
- [ ] `requirements.txt` with pinned versions (`package==1.2.3`)
- [ ] `.env.example` listing **every** variable the code reads, each with a short explanation, and secrets left empty
- [ ] How to create each secret or key, without showing yours
- [ ] Commands in order, one per code block: install, settings, database, certificate, seed users, start
- [ ] The address to open, and how to run the evaluation
- [ ] Common errors and their fixes

### 4. Design, architecture, workflow and logic

| Part | Include |
|---|---|
| Architecture diagram | Browser, frontend, backend, database, model provider, e-mail service |
| Folder guide | What each folder and main file does |
| Agent workflow | A diagram of the LangGraph steps and every branch |
| Decision logic | A table: when the agent replies in the chat, sends an e-mail, sends an acknowledgement only, or waits for staff |
| Harness | Input checks, output checks, retries and limits |
| Data | Database tables, what is encrypted, how long data is kept |
| Security and privacy | Sign-in, roles, personal data hidden from the model, PDPA points |
| Design choices | Why you built it this way, and what you would improve next |

### 5. Screenshots

At least these three, shown inside the README:

| Screenshot | Must show |
|---|---|
| Log in page | The sign-in screen |
| Customer screen | After a customer signs in, ideally with a chat reply |
| Staff screen | After staff sign in, ideally with a case waiting for approval |

Use test data only. No key, password, personal e-mail address or browser bookmark may be visible.

### 6. Seed users

Anyone who sets up your application must be able to sign in at once.

- [ ] One command that creates **at least one customer and one staff account**
- [ ] The customer is already verified (no e-mail code needed) and has sample orders
- [ ] The README lists their e-mail addresses and passwords
- [ ] Test values only, for example `customer@example.test`; never a password you use elsewhere
- [ ] A warning that these accounts are for local testing and must be removed before real use
- [ ] Running the command twice does no harm

### 7. Model declaration

| Item | Your answer |
|---|---|
| Provider and exact model name | |
| Cloud API or local model | |
| Where it is set (`.env` variable names) | |
| What it is used for (each call in the workflow) | |
| Settings changed from default, such as temperature | |
| Price per 1M input and output tokens in USD, with the date you checked | |
| Why you chose it, and other models you tried | |
| What data is sent to it, and what is hidden first | |
| How to switch to another model | |

### 8. Evaluation report: accuracy and cost per run

Commit it as `docs/EVAL_REPORT.md`. If your `.gitignore` excludes the results folder, copy the report out.

- [ ] Run with the **real model**; a pretend or mock model does not count
- [ ] At least **20 runs**, with the test questions included in the repository
- [ ] Expected result for each question, including refunds, legal threats, complaints and prompt injection
- [ ] Overall accuracy, and accuracy for each check
- [ ] Replies sent that should not have been, and any personal data that reached the model
- [ ] Input and output tokens, total cost, **cost per run** and cost per 1,000 requests
- [ ] Time per run (average and slowest)
- [ ] Date, model name and token prices used
- [ ] Each failed case, the reason, and what you would change
- [ ] The command to reproduce it

Report what you got. A lower score with a clear explanation is better than an unexplained 100%.

### 9. License

- [ ] A `LICENSE` file at the top of the repository (for example MIT or Apache-2.0), with the year and your name
- [ ] The README names the license
- [ ] Credit any code, data or images that are not yours, and check their licenses allow the use

## Before you submit

- [ ] Clone your repository into a new folder and follow your own README from the start
- [ ] Both seed users can sign in
- [ ] `.env`, certificate keys and cache folders are in `.gitignore`
- [ ] `.env` is not in the files **or in the commit history**. This must print nothing:

```
git log --all --oneline -- .env
```

- [ ] If a secret was ever committed, revoke it and make a new one. Deleting the file is not enough.
- [ ] Every link and screenshot opens on GitHub
