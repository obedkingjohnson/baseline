# Customising Baseline

A licensee makes the product their own from Settings. Nothing in this list needs a code change or a rebuild.

## Workspace

Settings, Branding stores the organisation that runs Baseline:

- Organisation name, address, timezone, date format and locale
- Product name shown in the sidebar, the browser title and report headers
- Logo for light backgrounds, logo for dark backgrounds, and a favicon
- Primary and accent colours, written into the theme tokens the interface already uses
- Login title and login text
- Email sender name and email footer

The preview on that page updates as you edit. Save writes the values. The sign-in page reads the public subset (name, colours, logos, login copy) and does not receive the email footer.

Light, dark and the system theme are a control in the header. Dark mode uses the same tokens.

## Grades

Settings, Rulebooks lists the six grades. Critical, Moderate, Low and Pass are scored. Not assessed and Informational are never scored, even if the form is changed. Labels and colours can be renamed. The grade key stays stable so an old analysis still means the same thing.

## Rulebooks

The platform default rulebook ships with Baseline. It grades Critical, Moderate, Low and Pass, and leaves Not assessed and Informational out of the score.

You can keep several rulebooks. Create one, or import JSON or YAML, and export either format. Assign a default rulebook on a client, or a rulebook on one asset. An asset rulebook wins over the client default, which wins over the platform default.

Per-asset include and exclude of a category or a single metric still works. An analysis that was uploaded earlier keeps the score it was given. Changing a threshold does not rewrite that stored score. The next upload uses the current rulebook.

## Report templates

Settings, Report templates holds more than one template. Each template has a cover title, header, footer, intro, conclusion, logo and colours, and the sections in the order you want, with any section switched off.

Intro, conclusion, header and footer accept variables:

- `{{client_name}}`
- `{{date}}`
- `{{score}}`
- `{{product_name}}`

The preview is the same HTML the cover uses. Mark one template as the default for a client.

## People, fields and tags

Members are invited by email from the Members page. The invite lasts seven days. If email is configured, Baseline sends the link. The creator also sees the link, so a server without mail can still hand it over. The invitee sets a password on the accept page.

Clients and assets have tags and custom fields. Field definitions (text, number, date, or a select list) are saved under Settings for the workspace, then filled in on the client or the asset.

## Notifications

Email, SMS and WhatsApp templates are edited per channel. The same variables are available: `{{asset}}`, `{{grade}}`, `{{client_name}}`, `{{product_name}}`, `{{date}}`, `{{score}}`. Channels stay off until their credentials are set in the server environment.

## CRM

CRM sync is optional. Zoho CRM is the provider included with Baseline. It stays off until `ZOHO_CLIENT_ID`, `ZOHO_CLIENT_SECRET` and `ZOHO_REFRESH_TOKEN` are set. Another provider is added in `services/core-service/app/services/crm_registry.py` by listing it next to Zoho. Credentials are never shown in the interface.

## First run

The first time a platform administrator signs in, a checklist offers branding, the rulebook, the first client and the first upload. A sample AIX capture is in `samples/aix-lab-01.txt`. The host name in that file is fictional.
