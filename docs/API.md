# 📡 API Reference

Base URL (dev): **http://localhost:8000/api**

Authentication:

- Protected endpoints accept the HTTP-only `access_token` cookie or an
  `Authorization: Bearer <accessToken>` header. The session behind the token
  must still be active, so logout and revocation apply immediately.
- `POST /token/refresh` and `POST /logout` use the HTTP-only
  `refresh_token` cookie.
- `POST /login` and `POST /sso/google` return `{ user, accessToken }` and set
  both cookies.
- JSON bodies and responses use camelCase.
- Interactive docs: http://localhost:8000/api/docs

Example for saving cookies with `curl`:

```bash
# Login and store cookies in cookies.txt
curl -i -X POST http://localhost:8000/api/login \
  -H "Content-Type: application/json" \
  -c cookies.txt -b cookies.txt \
  -d '{ "email": "admin@mail.com", "password": "ChangeMe123!",
        "appInstanceId": "11111111-1111-1111-1111-111111111111",
        "platform": "web" }'
```

---

## 🔐 Auth

### POST `/register`

Register a user with the **regular** role.

```bash
curl -X POST http://localhost:8000/api/register \
  -H "Content-Type: application/json" \
  -d '{ "firstName": "Alice", "lastName": "Doe",
        "email": "alice@mail.com",
        "password": "Password123!",
        "passwordConfirm": "Password123!" }'
```

**Response**: `201 Created` → `User` JSON. `409 Conflict` if the email is
taken.

---

### POST `/login`

Authenticate with email/password. Creates a session, sets both authentication
cookies, and returns the access token.

```bash
curl -i -X POST http://localhost:8000/api/login \
  -H "Content-Type: application/json" \
  -c cookies.txt -b cookies.txt \
  -d '{ "email": "admin@mail.com", "password": "ChangeMe123!",
        "appInstanceId": "11111111-1111-1111-1111-111111111111",
        "platform": "web", "pushToken": null }'
```

**Response**: `201 Created` → `{ user, accessToken }`

---

### POST `/token/refresh`

Get a new access/refresh pair using refresh cookie.

```bash
curl -i -X POST http://localhost:8000/api/token/refresh \
  -c cookies.txt -b cookies.txt
```

**Response**: `201 Created` → `{ ok: true }` and sets new cookies.
`401 Unauthorized` if the refresh token is missing, invalid, already rotated
or its session was revoked.

---

### POST `/logout`

Revoke the current session and clear cookies.

```bash
curl -X POST http://localhost:8000/api/logout \
  -c cookies.txt -b cookies.txt
```

**Response**: `201 Created` → `{ message: "Success" }`

---

### POST `/forgot-password`

Issue a reset token and send email (no user existence leak).

```bash
curl -X POST http://localhost:8000/api/forgot-password \
  -H "Content-Type: application/json" \
  -d '{ "email": "alice@mail.com" }'
```

**Response**: `201 Created` → `{ ok: true, message: "If that email exists, we sent a reset link." }`

---

### POST `/set-password`

Consume a token and set a new password.

```bash
curl -X POST http://localhost:8000/api/set-password \
  -H "Content-Type: application/json" \
  -d '{ "token": "<TOKEN_FROM_EMAIL>",
        "type": "reset",
        "password": "NewPassw0rd!",
        "passwordConfirm": "NewPassw0rd!" }'
```

**Response**: `201 Created` → `{ ok: true, message: "Password updated" }`

`type` is `invite` or `reset`. A reset revokes every active session of the
user.

> _Implementation note_: Password hashes live in `auth_identities` (`provider="password"`).

---

### POST `/sso/google`

Login with Google ID token. Uses the account already linked to that Google
user, otherwise the account with the same email, otherwise creates a regular
user. Requires `GOOGLE_CLIENT_ID` (`503` otherwise).

```bash
curl -X POST http://localhost:8000/api/sso/google \
  -H "Content-Type: application/json" \
  -d '{ "idToken": "<GOOGLE_ID_TOKEN>",
        "appInstanceId": "22222222-2222-2222-2222-222222222222",
        "platform": "web" }'
```

**Response**: `201 Created` → `{ user, accessToken }`

---

### GET `/user` _(Auth required)_

Current user profile, including the assigned role and its effective
permissions. The frontend can use these permissions for navigation and UX;
the backend remains the authorization authority.

```bash
curl http://localhost:8000/api/user \
  -b cookies.txt
```

---

## 📱 Devices (Auth required)

### POST `/devices/register`

Register or upsert a device by `appInstanceId`. Optional `pushProvider`
(`apns`, `fcm`, `webpush`, `none`) and a WebPush subscription
`webpush: { endpoint, p256dh, auth }`.

```bash
curl -X POST http://localhost:8000/api/devices/register \
  -b cookies.txt \
  -H "Content-Type: application/json" \
  -d '{ "appInstanceId": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
        "platform": "web",
        "pushToken": null,
        "locale": "en-US",
        "timezone": "Europe/Lisbon" }'
```

**Response**: `201 Created` → `{ id: "<DEVICE_ID>" }`

---

### POST `/devices/heartbeat`

Mark device as seen now. Revoked devices are ignored.

```bash
curl -X POST http://localhost:8000/api/devices/heartbeat \
  -b cookies.txt \
  -H "Content-Type: application/json" \
  -d '{ "appInstanceId": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa" }'
```

**Response**: `201 Created` → `{ ok: true }`

---

### PATCH `/devices/:id/token`

Update push token. `404` if the device is not yours, `400` if it is revoked.

```bash
curl -X PATCH http://localhost:8000/api/devices/<DEVICE_ID>/token \
  -b cookies.txt \
  -H "Content-Type: application/json" \
  -d '{ "pushToken": null }'
```

**Response**: `200 OK` → `{ ok: true }`

---

### GET `/devices`

List current user's active devices. Push credentials are never returned.

```bash
curl http://localhost:8000/api/devices \
  -b cookies.txt
```

---

### DELETE `/devices/:id`

Revoke a device and every active session tied to it. `404` if the device
is not yours.

```bash
curl -X DELETE http://localhost:8000/api/devices/<DEVICE_ID> \
  -b cookies.txt
```

**Response**: `200 OK` → `{ ok: true }`

---

## 🔐 Permissions (Auth required)

### GET `/permissions`

```bash
curl http://localhost:8000/api/permissions \
  -b cookies.txt
```

---

## 🛡️ Roles (Auth required + permission: `roles`)

### GET `/roles`

Returns active roles with their permissions. The internal `isActive` and
`isSystem` flags are omitted from this list response.

```bash
curl http://localhost:8000/api/roles \
  -b cookies.txt
```

### GET `/roles/:id`

```bash
curl http://localhost:8000/api/roles/<ROLE_ID> \
  -b cookies.txt
```

### POST `/roles`

Create a role with attached permissions.

```bash
curl -X POST http://localhost:8000/api/roles \
  -b cookies.txt \
  -H "Content-Type: application/json" \
  -d '{ "name": "moderator", "permissionIds": ["<PERMISSION_ID>"] }'
```

### PUT `/roles/:id`

Update a role.

```bash
curl -X PUT http://localhost:8000/api/roles/<ROLE_ID> \
  -b cookies.txt \
  -H "Content-Type: application/json" \
  -d '{ "name": "moderator", "permissionIds": ["<PERMISSION_ID>"] }'
```

### DELETE `/roles/:id`

Soft-delete (deactivate) non-system roles. System roles are returned
unchanged and cannot be renamed. Users of a deactivated role lose its
permissions.

```bash
curl -X DELETE http://localhost:8000/api/roles/<ROLE_ID> \
  -b cookies.txt
```

---

## 👥 Users (Auth required + permission: `users`)

### GET `/users` (paginated)

```bash
curl 'http://localhost:8000/api/users?page=1' \
  -b cookies.txt
```

Pages contain 7 users and return `{ data, meta: { total, page, lastPage } }`.
Optional `search` matches first name, last name, full name or email.

### GET `/users/:id`

```bash
curl http://localhost:8000/api/users/<USER_ID> \
  -b cookies.txt
```

### POST `/users`

Create a user and send invite email with password token.

```bash
curl -X POST http://localhost:8000/api/users \
  -b cookies.txt \
  -H "Content-Type: application/json" \
  -d '{ "firstName": "John", "lastName": "Smith",
        "email": "john@mail.com", "roleId": "<ROLE_ID>" }'
```

**Response**: `201 Created` → `User` JSON. `409 Conflict` if the email is
taken.

---

### PUT `/users/:id`

Update user and role.

```bash
curl -X PUT http://localhost:8000/api/users/<USER_ID> \
  -b cookies.txt \
  -H "Content-Type: application/json" \
  -d '{ "firstName": "John", "lastName": "Smith",
        "email": "john.smith@mail.com", "roleId": "<ROLE_ID>" }'
```

---

### PATCH `/users/me/info`

Update the current user's profile.

```bash
curl -X PATCH http://localhost:8000/api/users/me/info \
  -b cookies.txt \
  -H "Content-Type: application/json" \
  -d '{ "firstName": "Alice", "lastName": "Doe", "email": "alice@mail.com" }'
```

---

### PATCH `/users/me/password`

Change current user's password.

```bash
curl -X PATCH http://localhost:8000/api/users/me/password \
  -b cookies.txt \
  -H "Content-Type: application/json" \
  -d '{ "password": "NewPassw0rd!", "passwordConfirm": "NewPassw0rd!" }'
```

> This triggers an `auth_identity` upsert for `provider="password"` and signs
> out the user's other sessions.

---

### PATCH `/users/me/avatar`

Upload/replace avatar (`multipart/form-data`).

```bash
curl -X PATCH http://localhost:8000/api/users/me/avatar \
  -b cookies.txt \
  -F "avatar=@/path/to/image.jpg"
```

- Allowed: JPEG, PNG, GIF, WEBP (<= 5MB)
- Auto-resized to 512x512 WEBP before storage
- Previous avatar is deleted (best effort)
- Limited to 5 uploads per minute per user (`429` beyond that)

---

### DELETE `/users/:id`

```bash
curl -X DELETE http://localhost:8000/api/users/<USER_ID> \
  -b cookies.txt
```

**Response**: `200 OK` → `{ ok: true }`. You cannot delete yourself.

---

## 🔎 Error Shape (typical)

```jsonc
{
  "statusCode": 400,
  "message": "Invalid credentials",
  "error": "Bad Request",
}
```

Validation errors are `400` with `message` as a list of strings.

Common errors: `400 Bad Request`, `401 Unauthorized`, `403 Forbidden`,
`404 Not Found`, `409 Conflict`, `429 Too Many Requests`.

---

## 🧪 Notes for local testing

- Use `-c cookies.txt -b cookies.txt` with `curl` for routes that rely on cookies.
- Protected routes accept the `access_token` cookie or a Bearer access token.
- Default admin comes from seeder env: `DEFAULT_ADMIN_EMAIL`, `DEFAULT_ADMIN_PASSWORD`.

---
