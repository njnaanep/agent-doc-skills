# The settings file

`.claude/doc-skills.json` in the project, or a file named with `--config`. Every key is optional. An unknown key is an error, so that a misspelt safety setting is noticed. Every run of `capture.py` prints which file it used. Check the file with `python <skill>/scripts/settings.py --config <file>`.

## Top level

| Key | Meaning |
|---|---|
| `product` | What people call the application. |
| `areas` | The names of its areas, as they stand on screen. The `pr-summary` skill uses them. |
| `allowedWords` | For `pr-summary`: words its check would refuse but which mean something to this project's readers. |
| `guide` | The rest of this page. |

## `guide`

| Key | Meaning |
|---|---|
| `baseUrl` | Address of the application, such as `http://localhost:8080`. `--base` overrides it. |
| `signIn` | The sign-in form; see below. |
| `testCopyProof` | `{"path": "/", "text": "…"}`: text that this page contains on a test copy and nowhere else, such as a banner. It is checked before the password is typed. |
| `allowRequests` | Requests a capture may send although they could write. |
| `refuseRequests` | Requests to refuse although they look like reads, such as `GET /logout`. They win over everything else. A query or a slash at the end does not get a request past an entry without one. |
| `allowSockets` | `true` opens WebSockets. Nothing guards what goes through them. |
| `hide` | Selectors of elements to leave out of the pictures, such as a test banner. They stay on the page until the first `mark()`, `rect()`, `full_height()` or picture after it loads. |
| `paper` | `"letter"` (default) or `"a4"`. |

## Naming a request

`"METHOD /path"` means the server of the application, below the path of `baseUrl` if that has one; `"METHOD http://host:port/path"` means another one.

- `*` is any text without a slash, `**` any text.
- An entry matches an address with a query only if the entry has a `?`: `"POST /rpc?do=list"`. Otherwise a write named in the query would pass.
- `{"request": "POST /graphql", "body": "<regular expression>"}` also needs the pattern to be found in the body.
- With `body`, a request whose body is not text, such as a file or a compressed one, stays refused.
- A request that asks in a header to be treated as another method (`X-HTTP-Method-Override`) stays refused, whatever the entry says. Some servers read the method from a form field, often `_method`: for those, add a `body` pattern that rules the field out.
- A request to another machine stays refused without `--allow-remote`, whatever the entry says.

Allow what you have read the code of. A request that only reads is safe. One that renews a session or records the last visit is usually acceptable on a test copy. Do not allow one that reads and also writes, such as a list of messages that marks them as read, unless the user accepts the write on a test copy. Leave that part of the screen out of the picture instead. If it is a GET, name it under `refuseRequests`: reads are let through.

## `signIn`

| Key | Meaning |
|---|---|
| `path` | The page with the form. |
| `user`, `password`, `submit` | Selectors of the two fields and the button. The password field may appear only after the user name is entered, if no click is needed in between. |
| `done` | A selector that exists only once somebody is signed in. |
| `requests` | Requests that signing in sends. They are allowed during the sign-in only. |

For anything else, such as a second factor or another company's page, leave `signIn` out.

### Signing in from the capture script

Do not pass `--user`. Read the password from an environment variable; never write it into the script. The requests go under `allowRequests`.

```python
with capture.connect(a, out=a.out) as b:
    b.go("/login")
    b.wait("#user")
    b.type("#user", "ana")
    b.type("#password", os.environ["GUIDE_PASSWORD"])
    b.click("button[type=submit]")
    b.wait("nav")
```

## Finding out what a screen sends

The line `refused:` names an address once, without its query. If one address serves many calls, it does not tell which of them were refused. For a first look, let the capture script write down what it is asked and refuse all of it:

```python
asked = set()

def decide(request):
    try:
        call = json.loads(request.body)["method"]   # whatever names the call in this application
    except (ValueError, KeyError, TypeError):
        call = None
    asked.add((request.method, request.path, call))
    return False

try:
    with capture.connect(a, out=a.out, decide=decide) as b:
        b.go("/contacts")
        b.sleep(5)             # not wait(): what the screen reads was refused, so it stays empty
finally:
    print(sorted(asked, key=str))
```

- Write down the name of the call only: a body or a query can hold a password or somebody's data. If the query names the call, take the name from `request.url`.
- Read the line `refused:` as well. The function is not asked about a body that is not text, about another machine without `--allow-remote`, or about what `refuseRequests` names.
- A screen often sends its next requests only after the first ones were answered. Allow what you have checked and look again.

## Applications that read through POST

Three cases, simplest first:

1. **Reads have their own addresses.** List them: `"POST /api/*/search"`.
2. **One address, and the body tells.** Use a body pattern. For GraphQL: `{"request": "POST /graphql", "body": "^(?!.*\\bmutation\\b)"}`, provided that the queries are sent as text. If only their names or hashes are sent, use the third way.
3. **The body has to be understood.** Pass a function from the capture script. It gets every request the settings leave refused, and allows one by returning `True`:

   ```python
   READS = {"search", "read", "count"}

   def decide(request):          # .method, .url, .path, .body, .headers
       if request.method != "POST" or not request.path.startswith("/rpc/"):
           return False
       return json.loads(request.body)["method"] in READS

   with capture.connect(a, out=a.out, decide=decide) as b:
   ```

   Judge by what the server acts on. If it goes by the body, do not go by the address. A function that fails refuses the request. It is not asked about a body that is not text: that stays refused.
