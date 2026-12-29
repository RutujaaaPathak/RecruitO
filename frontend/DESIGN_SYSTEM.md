# RecruitO design system

Used by every page: public, candidate, company and admin.

- **Tokens:** `src/styles/system.css`
- **Components:** `src/components/system`
- **Landscape on the dashboards:** `src/components/landscape` and `src/styles/landscape.css`
- **Dialogs:** `src/components/system/Modal.tsx`
- **Classes for native buttons, fields, tables and tags:** `src/components/system/styles.ts`
- **Charts:** `src/components/system/charts.tsx`
- **Frame for the signed-in areas:** `src/components/shell` (`Rail`, `Drawer`, `TopBar`, `SkipLink`)
- **Candidate shell:** `src/components/candidate` and `src/pages/user_dashboard/DashboardLayout.tsx`
- **Company shell:** `src/components/company/navigation.ts` and `CompanyLayout.tsx`, `Sidebar.tsx`, `Navbar.tsx` in `src/pages/company_dashboard`
- **Admin shell:** `src/components/admin/navigation.ts` and `AdminLayout.tsx` in `src/pages/admin_dashboard`
- **Public pages:** `src/components/public` (`AuthPage`, `ProductShot`, `ThemeButton`), `src/pages/landing` and `src/pages/auth`
- **Theme:** candidates `src/lib/theme.ts`, stored in the account with a copy in the browser for the first paint. All others `src/lib/browserTheme.ts`, stored in the browser. Without a choice they follow the system

## Idea

Hiring is a climb. Each dashboard opens on a mountain trail whose four camps are the stages Applied, Shortlisted, Interviewed and Accepted, and every light on it is a real application. Around that one picture everything is quiet: plain surfaces, clear type, one accent.

The light theme is day, the dark theme is night. By day the accent is the deep blue of the hills, by night the gold of the logo, like a lantern. The accent means *selected*, *main action* or *progress*, nothing else. `sun` is the gold in both themes, for marks without text.

## Landscape

- `Landscape` takes the stages with their counts and links. With `lights` each light shows its application on hover and opens it. `Foot` holds the content below and lies over the foot of the hill
- It only shows real counts. While loading or after a failure the trail stays empty and the panel below says why. Closed applications are named at the side
- One light is one application until a camp would be overcrowded. Then the scene says how many one light stands for
- The sky follows the visitor's clock: morning, day, evening, night
- Words on the hill use `rc-hill`, words on the sky `--said`. Measure contrast on the rendered picture, for all four parts of the day in both themes
- Only the dashboards have a landscape. Do not use it as decoration elsewhere

## Motion

- The arrival (sun rises, trail lights up, lights walk to their camp) plays once per visit, not on each return to the dashboard
- What moves all the time (clouds, stars, the ring at the newest light) is a layer of its own and only changes `transform` or `opacity`
- `sweep` in `src/lib/sweep.ts` changes the theme in a circle that opens from the button. Use it for every theme button
- Charts grow once with `rc-grow-x` or `rc-grow-y`
- Everything stands still with `prefers-reduced-motion`

## Colors

Name the job, not the color. Each name has a value for both themes, so no `dark:` is needed.

| Use | Classes |
|---|---|
| Page, sidebar, panel, hover or inset | `bg-canvas`, `bg-rail`, `bg-surface`, `bg-sunken` |
| Text: main, second, least | `text-ink`, `text-soft`, `text-faint` |
| Lines: divider, control | `border-line`, `border-line-strong` |
| Accent: button, text, background | `bg-brand` with `text-on-brand`, `text-brand-ink`, `bg-brand-tint` |
| States | `info`, `good`, `warn`, `bad`, each with a `-tint` background |

A state is always written in words. Color only supports it.

## Type

Bricolage Grotesque for `h1`, `h2` and large figures (`font-display`), Geist for everything else. Both are served from our own files (SIL Open Font License).

**Logo.** The round part of the R is the O: a golden ring that, with the leg, is also a looking glass. Use `Logo` from `components/Logo` and set only its font size: the gold is `sun` in both themes, the rest takes the text colour, and the name stands in the display font. `public/assets/icon.svg` is the same mark in white and gold on a blue tile, for the browser tab. Do not recolour it, and do not set the name in another font beside it.

| Role | Style |
|---|---|
| Landing headline | 42 px on phones, 60 px wide, semibold, tracking -0.045em |
| Landing section title | 28 px on phones, 34 px wide, semibold |
| Dashboard greeting | 34 px on phones, 44 px wide, semibold, tracking -0.02em |
| Page title | 26 px, semibold, tracking -0.015em |
| Figure | 28 px, semibold, `tabular-nums` |
| Panel title | 15 px, semibold |
| Text | 15 or 14 px |
| Label | 12 px, medium, sentence case |

## Space and shape

- Between panels 24 px, inside panels 20 px, between related lines 4 to 8 px
- Radius: panel 12 px, control 8 px, tag 6 px
- Panels have a thin line and hardly any shadow. Only things that float have a real shadow. Never put a panel in a panel
- Controls: 40 px high on phones, 32 to 36 px on wide screens

## Components

| Component | Use |
|---|---|
| `PageHeader` | Title, one line of text, optional actions |
| `Panel`, `PanelHeader` | A framed area with its title |
| `Modal`, `ConfirmDelete` | Every dialog. Keeps the focus inside, closes with Escape, not by a press beside it |
| `Notice` | The result of an action or a warning: `good`, `bad`, `warn`, `info` |
| `Facts` | Named facts of one thing, such as a job |
| `EmptyState` | A list without entries, with what fills it |
| `BackButton` | Returns to the list a page belongs to |
| `ButtonLink` | Opens a page. One `primary` per view |
| `TextLink` | Quiet link in a header |
| `Tag` | A state in words |
| `Progress` | A percentage, with a label for screen readers |
| `Placeholder` | Keeps the place while loading |
| `Initials` | Avatar without a picture |
| `Columns` | Counts over time, with a tip on hover and a table for screen readers |
| `Bars` | Named counts with the number beside each bar |

Every control uses `rc-focus` for a visible keyboard focus. Native controls take `button.primary`, `button.secondary`, `field`, `table.row` and so on from `styles.ts`. Do not write these classes again in a page.

## Candidate pages and shared parts

- Every page follows both themes. Never write `text-white` or `bg-white/5`, use the tokens.
- Inside `.rc-app` the shared `Button` and default borders take their colors from the tokens (`system.css`).
- Some parts are also used by company pages, for example `learningShared.tsx`, `InterviewSchedule.tsx` and `OfferParts.tsx`. Both areas stand in `.rc-app`, so their `rc:` classes (`rc:bg-surface`) apply in both. The classes without the prefix are the older look.
- The camera area stays dark in both themes, and the resume preview stays white because it shows paper.
- Check a changed page in both themes at 390 and 1440 px.

## Company pages

- `CompanyLayout` stands in `.rc-app`. Pages scroll inside its `main`.
- An application without a match score says "Not scored", never 0%.
- `navigation.ts` lists every entry with the permissions it needs. The server checks each request again.
- A figure comes from the company's own records. If it could not be loaded, say so and never show zero. Counting rules are in `metrics.ts`.
- A match score is only a match score. Never present it as a chance of being hired.

## Admin pages

- `AdminLayout` stands in `.rc-app` and uses the shared `Rail`, `Drawer` and `TopBar`. New entries go into `navigation.ts`.
- Lists of accounts, companies, jobs and so on are all `Records.tsx`. Pass `part` when the list stands inside another page.
- Every change for other people is confirmed with `Ask` from `AdminData.tsx`, never with `window.confirm`. Use `danger` when it takes something away.
- `adminRequests.ts` has the request hook and the class names of these pages. Filters use `control` (as wide as its content), forms use `field` (full width).
- Daily activity uses one color and one chart per measure. The heading names the measure, so color does not have to.

## Public pages

- The text of the landing page is in `content.ts`, the plans in `src/utils/pricing-plan.ts`, the privacy page in `src/pages/privacy/content.ts`. Only describe what the product does today. No invented customers, numbers or quotes.
- Pictures are real screenshots with made-up data in `public/product`, one per theme and size. They always carry "Shown with sample data". Take new ones when a dashboard changes.
- Nothing is loaded from other websites.
- Sign in, sign up and password reset stand in `AuthPage`. Every field has a visible label, a placeholder is not a label.
- Every button does something. Plans open the sign up page, because there is no payment yet.
