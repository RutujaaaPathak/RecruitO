# Putting RecruitO on a server

Everything runs on **one Linux server** with Docker. The files are in [infra/production](infra/production).

| Part | What it does |
|---|---|
| `web` | Serves the website, gets the https certificate by itself, passes `/api` to the API. The only part with open ports. |
| `api` | The FastAPI server and its background work. |
| `worker` | Runs coding tests in locked sandboxes without network, secrets or database access. |
| `runner` | Runs code that the API needs at once. The API itself has no access to Docker. |
| `db` | PostgreSQL 17 with pgvector. |
| `redis` | Shared limits and wake-ups. Nothing in it must survive. |
| `migrate` | Runs before the API on every start: updates the database, creates the first administrator, then ends. |

Https is required, not optional: browsers allow the camera and microphone for video interviews only on https.

## What you need

1. **A server**: Ubuntu 24.04, an Intel or AMD processor, **4 processors, 8 GB memory, 60 GB disk**. ARM servers are not tested.
   Shared website hosting and static hosts cannot run this project, because coding tests need Docker.
2. **A domain** whose DNS `A` record points to the server.
3. **An email account for sending codes** (for Gmail an App Password). Without it nobody can sign up. Many hosting
   companies block port 587 on new servers; ask them to open it, or use an email service that offers another port.
4. **An AI key** for interviews, chat and question generation. Check its daily limit against the number of users you expect.

## Decide before the website is public

- **Privacy page.** It is at `/privacy` and describes what the code does today. Read it, have someone who knows the law in
  your country check it, and choose the address people may write to (`CONTACT_EMAIL`). When the handling of data changes,
  change `frontend/src/pages/privacy/content.ts` too.
- **Prices.** Paid plans are shown as "Coming soon", because there is no payment system.
- **Local database password.** A word in `Trial.txt`, which is on GitHub, is also the database password of the development
  computer. Change it there. The server has its own password, so it is not affected.

## First installation

On the server, as a user who may run Docker:

```sh
curl -fsSL https://get.docker.com | sh
sudo ufw allow OpenSSH && sudo ufw allow 80 && sudo ufw allow 443 && sudo ufw enable

sudo mkdir -p /opt/recruito && sudo chown "$USER" /opt/recruito
git clone <address of the repository> /opt/recruito
cd /opt/recruito/infra/production

cp .env.example .env && chmod 600 .env
nano .env                                   # fill in every value; make secrets with: openssl rand -hex 32
stat -c %g /var/run/docker.sock             # put this number in DOCKER_GID

docker compose --profile build build        # 10 to 20 minutes the first time
docker compose up -d --wait
docker compose ps                           # every line must say healthy
```

A private repository needs a read-only deploy key on the server (GitHub, repository settings, Deploy keys).

Use **new** secrets. Never copy `backend/.env` from your own computer to the server.

The API refuses to start with unsafe settings and names each one: `docker compose logs api`.

## Check it before you tell anyone

- [ ] `https://your-domain` opens with a lock, and `http://` moves to `https://`.
- [ ] Sign up as a candidate with a real email address. The code arrives. Reset the password once.
- [ ] Sign in as the administrator, turn on two-step sign in under Settings, and open **System health**.
- [ ] Sign up as a company and approve it as the administrator under Companies. Only then can it post a job.
- [ ] Post a job, apply as the candidate, open the applicant.
- [ ] Upload a resume and download it as PDF.
- [ ] Run a coding test in Python, Java and C++.
- [ ] Do one video interview with camera and microphone on a phone.
- [ ] Make a backup and look at its size (next section).

## Backups

```sh
sudo ./backup.sh                            # /var/backups/recruito, keeps 14 days
sudo crontab -e                             # 15 2 * * *  /opt/recruito/infra/production/backup.sh >> /var/log/recruito-backup.log 2>&1
sudo ./restore.sh /var/backups/recruito/recruito-2027-01-05-0215
```

Copy the files to a second, private place. They hold resumes and personal data. Keep `.env` safe as well: a new
`SECRET_KEY` signs everyone out, and accounts with two-step sign in cannot use their codes any more.

## Updates

```sh
sudo ./backup.sh
git pull
docker compose --profile build build
docker compose up -d --wait
```

The site is away for about a minute. An open browser tab loads the new version by itself.

To go back, check out the earlier commit and build again. If the update changed the database, restore the backup too.

## When something is wrong

| Sign | Look here |
|---|---|
| No certificate | `docker compose logs web`. The DNS record must point to this server, and ports 80 and 443 must be open. |
| The API restarts | `docker compose logs api`. Unsafe or missing settings are listed there. |
| No email arrives | `docker compose logs api | grep -i smtp`, then ask the hosting company about port 587. |
| Coding tests do not run | **System health** in the admin pages, `docker compose logs worker`, and `DOCKER_GID`. |
| Slow or killed | `docker stats`. Raise `API_MEMORY` and `DATABASE_MEMORY` in `.env` on a larger server. |

## Changing packages

`backend/docker/api/constraints.txt` fixes the version of every Python package. Without it a new image silently takes newer
ones: bcrypt 5, for example, breaks every sign in. After an update, run the tests and write the list again.

The browser tests need a website that calls the test server. Build it with `VITE_API_URL=http://127.0.0.1:8000`.
For a server, build without that setting, as the images do.

## Moving existing data

A new server starts empty, with only the administrator. That is the better choice for a launch, because the database on
the development computer holds test accounts. To move it anyway, make a dump there with `pg_dump -Fc`, and use
`restore.sh` with that dump and a `.resumes.tar.gz` of `backend/app/uploads`.
