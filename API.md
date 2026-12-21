# Vision Team API (contract for the FastAPI backend)

Base: `/api`. JSON in/out. Auth: httpOnly session cookie `pp_session` (Secure, SameSite=Strict).
Practice (tenant) = resolved from the `Host` header via `practice_domains`. Every query filters on that practice_id.
Errors: `{ "detail": "Dutch message shown to the user" }` with 400/401/403/404/409/429.

## Branding (public, no login)
| Method | Path | Returns |
|---|---|---|
| GET | /brand | `{name, short_name, slug, is_demo, known, theme:{--pri,...,headings,mark}, logo, mark, theme_color, v}` for the practice of this domain; unknown domain gives the Vision Team default with `known:false` |
| GET | /brand/{file} | logo.png, mark.png, icon-192.png, icon-512.png, maskable-512.png, apple-touch-icon.png, favicon.png (practice file or default) |
| GET | /manifest.webmanifest | PWA manifest with this practice's name, colours and icons |

A practice with `is_demo` runs entirely in the browser (DemoAPI with voorbeelddata); nothing is stored.

## Session
| Method | Path | Body | Returns |
|---|---|---|---|
| GET | /session | | `{user, practice, users, rooms, blocks}` or 401 |
| POST | /auth/login | `{username, password}` | same as /session, sets cookie. 429 after 5 failures / 15 min |
| POST | /auth/logout | | `{ok}` |
| POST | /me/password | `{old_password, new_password}` | `{ok}` (min 10 chars, clears must_change_pw) |

`user`: `{id, username, full_name, initials, color, role: 'admin'|'member', must_change_pw}`
`blocks`: `[{slot, label, weekdays:[1..7], options:[{start:'16:00', end:'20:00', default:true}, ...]}]` (grouped from `time_blocks`)

## Agenda
| GET | /bookings?from=YYYY-MM-DD&to=YYYY-MM-DD | | `[{id, date, room_id, slot, start, end, user_id, note, series_id}]` |
|---|---|---|---|
| POST | /bookings | `{date, room_id, slot, start, end, user_id, note, repeat_weeks}` | `{created:[...], skipped:[dates]}`; 409 if nothing free. Members can only book for themselves; start/end must match a `time_blocks` option for that slot |
| DELETE | /bookings/{id}?series=0\|1 | | owner or admin; series=1 deletes this and later bookings in the series |

## Aanmeldingen
| GET | /requests?scope=mine\|open | | mine = `assigned_to = me`; open = `assigned_to IS NULL`. Both exclude `afgesloten`. Never return requests assigned to someone else |
|---|---|---|---|
| PATCH | /requests/{id} | `{assigned_to?: id\|null, status?}` | Only on open requests or own requests. Members may assign only to themselves; admins to anyone. Assigning sends push + mail to the assignee |
| GET | /counts | | `{open, mine_new, unread}` (badges) |
| POST | /intake/{source_code} | header `X-Api-Key`; `{full_name, email, phone, language, preferred_user?, message, external_ref?}` | Used by praktijkanka.be form, turkpsikolog.be and the phone agent. Notifies admins |

## Chat
| GET | /threads | | `[{id, title, email_notify, unread, last:{user_id, body, has_image, created_at}}]` |
|---|---|---|---|
| POST | /threads | `{title, email_notify}` | thread |
| GET | /threads/{id}/messages?after_id= | | `[{id, user_id, body, image_url, created_at}]` |
| POST | /threads/{id}/messages | multipart `body`, `image` (jpeg/png/webp, ≤10 MB) | message; push to others, mail if `email_notify` and user pref `email_chat` (throttle: max 1 mail per thread per 15 min) |
| POST | /threads/{id}/read | `{last_id}` | `{ok}` |
| GET | /files/{file_key} | | image, only for logged-in users of the same practice |

## Me / admin
| GET/PUT | /me/prefs | `{push_enabled, email_chat, email_request}` | prefs |
|---|---|---|---|
| POST | /push/subscribe | PushSubscription JSON | `{ok}` |
| GET | /me/ical | | `{url: 'webcal://anka.visionteam.be/api/ical/{ical_token}.ics'}` |
| GET | /ical/{token}.ics | | public iCal feed of that user's bookings (token is the secret) |
| GET | /admin/users | | all users of the practice |
| POST | /admin/users | `{username, full_name, email, password, role, color}` | user (must_change_pw = 1) |
| PATCH | /admin/users/{id} | `{role?, active?, color?, full_name?, password?}` | user; password = temporary, forces change and ends sessions |
