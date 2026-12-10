# LokiSpace Learning Platform

## Local setup

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py runserver
```

Edit `.env` with provider credentials. Never commit `.env` or share provider
secrets in chat.

## Supabase Storage

Create two **public** Supabase Storage buckets named `tracks` and `videos`.
Set their file-size limits to 50 MB and 500 MB, respectively, and allow only
the audio types MP3, OGG, and WAV in `tracks`, and MP4, WebM, and OGG video in
`videos`. The Supabase project plan must permit the 500 MB video limit.

Set `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_AUDIO_BUCKET`, and
`SUPABASE_VIDEO_BUCKET` in the Django service environment. The service-role key
must remain server-side; do not use it in browser code or commit it. After a
logged-in user submits media, Django creates a short-lived signed upload URL
through Supabase's Storage API. The browser sends file bytes directly to Storage;
PostgreSQL stores the public media URL and catalog metadata, not the file bytes.

This implementation uses a single signed `PUT` upload. Supabase recommends
resumable uploads for files larger than 6 MB, so a network interruption during
a large upload requires starting it again. See the
[Supabase Storage upload guide](https://supabase.com/docs/guides/storage/uploads/standard-uploads).
Download links for public objects include `?download=1`, following the
[Supabase download guide](https://supabase.com/docs/guides/storage/serving/downloads).

## Deploy to Render

1. Push this repository to GitHub, then choose **New + → Blueprint** in Render
   and select the repository. Render reads [render.yaml](./render.yaml) to
   create the Django web service and PostgreSQL database, and connect the
   database through `DATABASE_URL`.
2. Wait for the first deployment to finish. The blueprint generates a
   production `SECRET_KEY`, sets `DEBUG=False`, collects static assets, and
   applies migrations during build.
3. In the Render web service's **Environment** settings, add any optional
   Google, Paystack, Stripe, email, and Supabase variables from `.env.example`.
   Configure Supabase as described above to enable direct audio and video
   uploads. Save and redeploy after changing environment variables.
   Django automatically trusts Render's `RENDER_EXTERNAL_HOSTNAME` for host
   validation and CSRF, including when Render assigns a generated `onrender.com`
   hostname.
4. Set the Google OAuth authorized redirect URI to
   `https://<your-host>/accounts/google/login/callback/`.
   Update `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` if using a custom domain.
5. Create the first production admin from the service's Shell:

   ```sh
   python manage.py createsuperuser
   ```

   Then visit `https://<your-host>/admin/`.

The included Blueprint uses Render's free web-service and database plans for
evaluation. Free databases are temporary and can expire; choose a paid,
persistent PostgreSQL plan for real users. SQLite and the checked-in local
database are not used on Render. Profile images are stored on the service
filesystem by default and may not persist across deploys. If Supabase Storage
is not configured, BloodBeat audio and DemonTube video uploads also use that
filesystem; configure the Supabase buckets above for durable media storage.

If deploying an existing manually-created Render service, configure its
`DATABASE_URL` to point to a persistent PostgreSQL database, then run
`python manage.py migrate` from the service Shell. A fresh database will have
empty tables until migrations are applied; any data stored in a previous
ephemeral SQLite database is separate and is not migrated automatically.

## Deploy to Vercel

1. Import the GitHub repository into Vercel. Vercel detects Django from the
   root-level `manage.py` and serves the WSGI application in
   `rest/wsgi.py`; no custom `vercel.json` is needed. Vercel also runs
   `collectstatic` during the build and serves static files from its CDN.
2. Before the first deploy, configure these **Production** environment
   variables in the Vercel project:
   - `SECRET_KEY`: a unique, private Django secret.
   - `DEBUG`: `False`.
   - `DATABASE_URL`: a persistent PostgreSQL connection string. Use the
     provider's pooled connection URL when available; production does not fall
     back to SQLite.
3. Deploy the project. Vercel's `VERCEL_URL`, `VERCEL_BRANCH_URL`, and
   `VERCEL_PROJECT_PRODUCTION_URL` are added automatically to `ALLOWED_HOSTS`
   and `CSRF_TRUSTED_ORIGINS`. If you use another custom domain, add its
   hostname to `ALLOWED_HOSTS` and its full `https://` origin to
   `CSRF_TRUSTED_ORIGINS`, then redeploy.
4. Apply database migrations after the database and environment variables are
   configured. From a Vercel-linked local checkout with the Vercel CLI
   installed, run:

   ```sh
   vercel env run --environment=production -- python manage.py migrate
   ```

   This runs migrations against the linked project's environment without
   copying its secrets into a file. Run it again after adding new migrations.
5. Add optional Google, Paystack, Stripe, email, and Supabase settings from
   `.env.example` to Vercel's Production environment as needed. Set the Google
   OAuth callback and payment webhooks to your deployed domain. Supabase's
   service-role key must remain a server-side environment variable.
6. To enable durable BloodBeat audio and DemonTube video uploads, create the
   public Supabase buckets described above and add the Supabase environment
   variables to Vercel. Files upload directly from the browser to Supabase
   Storage, avoiding Vercel Functions' request-size limit.

Vercel runs Django as a serverless function. Use persistent PostgreSQL and
external object storage for profile uploads: files written to the function's
local filesystem are not durable. Static assets are handled separately by the
Vercel CDN. Serverless database connections are not kept open between requests.
New audio and video uploads use Supabase Storage; PostgreSQL stores their URLs
and catalog metadata, not the large media bytes. Existing files saved to
Django's local media directory are not automatically moved and may not persist
across deployments.

## Gmail SMTP

Set `EMAIL_HOST_USER` and `EMAIL_HOST_PASSWORD` in `.env`. Use a Google
App Password (with 2-Step Verification enabled), not your regular Google
account password. SMTP uses `smtp.gmail.com:587` with TLS by default. If no
SMTP password is configured, development email is printed to the console.

Student registration sends an email verification link; the account cannot log
in until the link is used. Every password or Google sign-in then requires a
six-digit email code that expires after 10 minutes. The login page uses the
configured email backend, so set `EMAIL_HOST_PASSWORD` before enabling this for
real users. The portal also emails account activity notices after signup and
after a login code is successfully verified. Activity-notice delivery failures
are logged and do not prevent account creation or login.

## Google sign-in

Create a Google OAuth web client and set `GOOGLE_OAUTH_CLIENT_ID` and
`GOOGLE_OAUTH_CLIENT_SECRET` in `.env`. Add this authorized redirect URI to the
Google client (adjust the host/port for your deployment):

```text
http://127.0.0.1:8000/accounts/google/login/callback/
```

The Google sign-in button appears when both values are configured. First-time
Google users are asked for their phone number and gender to create their
LokiSpace student profile.

## Newsletter

The homepage newsletter form saves a unique email subscription in the portal
database. Manage subscriber records from Django admin. Email campaign delivery
is not configured by this feature.

## Course enrollment and instructor verification

Applicants sign in and submit their teaching qualifications, experience, and
motivation at `/teach/apply/`. Staff review applications in Django admin under
**Instructor applications**, approving or rejecting them with the list actions.
After approval, assign the instructor to a course in the course's admin form;
only approved applicants are available for assignment, and only verified,
assigned instructors can manage that course.

Each course has its own one-time enrollment price, initially **₦5,000**.
Administrators can change the price in the course form. Students are enrolled
only after Paystack or Stripe confirms the exact course fee; this purchase is
separate from the optional monthly membership. Paystack course payments need a
valid `PAYSTACK_SECRET_KEY` but do not use the recurring `PAYSTACK_PLAN_CODE`.
Stripe course payments use the configured Stripe secret and webhook signing
secret. Configure Paystack's `charge.success` and Stripe's
`checkout.session.completed` events at the webhook URL described below so
enrollment is granted even if the student does not return from checkout.

## Course assignments

Course instructors and staff can open a course's **Manage assignments** page
from the course catalog to create assignment instructions and optional due
dates. Enrolled students can submit or update answers with up to five supported
file attachments, with a 4 MB total per submission. Attachments are stored in
PostgreSQL, so they count toward database storage and should be included in
database backup and capacity planning. Only the enrolled student and course
instructors/staff can download a submission's files. Instructors can review
submissions and grade them from that course page; staff can manage all courses.
Assignment and submission records are also available in Django admin.

## Paid LokiSpace Covenant Pro membership

The monthly membership is **₦5,000**. Course browsing and course enrollment are
separate from the optional portal membership.

### Configure Paystack

1. In Paystack, create a recurring monthly plan for **₦5,000 NGN**. Copy its
   plan code from the same environment (test or live) as the secret key.
2. Set `PAYSTACK_SECRET_KEY` and `PAYSTACK_PLAN_CODE`. Use `sk_test_...` for
   test checkout or `sk_live_...` for real charges. In production, add these
   values as Vercel Production environment variables; never commit or share
   secret keys.
3. Configure the Paystack webhook URL as
   `https://<your-host>/webhooks/paystack/`.

### Configure Stripe

1. Set `STRIPE_SECRET_KEY` to a test key (`sk_test_...`) for test checkout or
   a live key (`sk_live_...`) for real charges. Confirm your Stripe account
   supports recurring NGN payments before enabling live billing.
2. Configure a webhook endpoint at `https://<your-host>/webhooks/stripe/` for
   `checkout.session.completed`, `invoice.payment_failed`,
   `customer.subscription.updated`, and `customer.subscription.deleted`.
3. Set the endpoint's signing secret as `STRIPE_WEBHOOK_SECRET`. In production,
   add both values as Vercel Production environment variables; never commit or
   share secret keys.

The membership page labels each available provider as **Test** or **Live**.
Test credentials never charge real money. Live recurring billing and
subscription-status updates require valid live provider credentials and
configured webhooks.

## Portal URLs

- `/` — portal home and newsletter signup
- `/courses/` — searchable course catalog
- `/teach/apply/` — instructor application and status
- `/membership/` — paid membership status and checkout
- `/accounts/login/` — username/password login and configured Google sign-in
- `/accounts/google/login/` — Google OAuth initiation
- `/dashboard/` — student dashboard
- `/admin/` — staff instructor verification, course, and subscriber administration
