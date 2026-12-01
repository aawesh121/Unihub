# UniHub - University Projects Management System

Students submit finished university projects. Teachers review them. Approved projects join a shared library that other students can browse, preview and download.

**Tech stack:** HTML, CSS, Python (Flask), SQLite

## Team

| Name | GitHub |
|------|--------|
| Aawesh Bhattarai | `@your-username` |
| Diwakar Sharma | `@teammate-username` |

## How it works

1. **Student uploads a project.** Project ZIP, logsheet, report, screenshots and PPTX.
2. **Project goes to Pending review.** It is saved but hidden from the library.
3. **Teacher reviews it.** View details, preview or download files, then approve, reject, or request corrections with a comment.
4. **Approved projects go live.** They appear in the library automatically. Projects with requested corrections go back to the student, who fixes them and resubmits.
5. **Other students browse the library.** Logged-in users can search, preview and download the materials.

| Status | Visible to |
|--------|-----------|
| Pending, Corrections requested, Rejected | The owner and teachers |
| Approved | Every logged-in user |

## Getting started

```bash
git clone https://github.com/<your-username>/UniHub.git
cd UniHub

python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt

python app.py                   # creates unihub.db on first run
```

Open http://127.0.0.1:5000.

- Students register freely.
- Teachers must enter the teacher code when registering. Default is `unihub-teacher`; change it with the `TEACHER_CODE` environment variable.
- Set `SECRET_KEY` before deploying anywhere public.
- Reset the database with `flask --app app init-db`.

## Project structure

```
UniHub/
├── app.py              # routes, uploads, review logic
├── schema.sql          # users, projects, files
├── requirements.txt
├── templates/          # Jinja2 HTML pages
├── static/css/         # stylesheet
└── uploads/            # uploaded files (not committed)
```

Allowed files: ZIP for the project; PDF/DOC/DOCX for the report; PDF/DOC/DOCX/XLS/XLSX for the logsheet; PNG/JPG/GIF/WEBP for screenshots; PPT/PPTX for the presentation. Limit: 100 MB per submission.

## Team workflow

1. Never commit to `main` directly. Create a branch: `git checkout -b feature/short-name`
2. Commit small and often with clear messages.
3. Push the branch and open a Pull Request; your teammate reviews and merges.
4. Pull `main` before starting new work: `git pull origin main`

## License

MIT - see [LICENSE](LICENSE).
