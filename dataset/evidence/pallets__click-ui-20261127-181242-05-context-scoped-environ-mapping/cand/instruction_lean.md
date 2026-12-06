# Let a Context resolve envvars from its own mapping instead of `os.environ`

I embed Click CLIs in a server and run commands concurrently, so I can't point envvar lookups at an alternate environment without mutating process-global `os.environ`. `CliRunner` has the same problem because it patches `os.environ` on every invocation. I'd like a context-scoped environment mapping, plus a `CliRunner` mode that uses it instead of patching.

## Interface

```python
import click
from click.globals import get_current_environ   # also click.get_current_environ
from click.testing import CliRunner

click.Context(command, parent=None, ..., show_default=None, environ=None)  # new last param
ctx.environ  # Mapping[str, str] | None

click.get_current_environ() -> Mapping[str, str]

CliRunner(charset="utf-8", env=None, echo_stdin=False, catch_exceptions=True,
          capture="sys", env_mode="os")  # env_mode: "os" | "context", new last param
runner.env_mode
```

`environ` can be supplied in three ways:
- `Context(..., environ=m)`
- `context_settings={"environ": m}`
- an extra keyword to `main()`, `make_context()` or `CliRunner.invoke()` (which forwards it to `main`)

## Rules

| Situation | Required behaviour |
|---|---|
| `environ=m` given | `ctx.environ is m`. It is not copied, so later changes to `m` are seen by later lookups. Any `Mapping` (e.g. `MappingProxyType`) works. |
| `environ` is `None` | Inherits `parent.environ`. With no parent it is `None`. `{}` is not `None`; it is used as-is and finds nothing. |
| `ctx.environ` is not `None` | Explicit `envvar` (options and arguments) and the auto `{PREFIX}_{NAME}` name read **only** from `ctx.environ`. Values present only in `os.environ` are ignored. |
| `ctx.environ` is `None` | `os.environ` is read live at lookup time, as today. |
| Missing key or `""` | Treated as unset in either source. |
| `get_current_environ()` | Returns the active context's `environ` (same object) if it is not `None`. Otherwise, including when no context is active, returns the `os.environ` object itself. |
| Invalid `env_mode` | Raises `ValueError`: `env_mode='x' is not valid. Choose from 'os' or 'context'.` (uses the value's repr). |
| `env_mode="os"` (default) | Unchanged: patches `os.environ`, removes `None` keys, restores afterwards. An `environ=` extra is forwarded to `main`. |
| `env_mode="context"` | `invoke` builds a new `dict` and passes it as `environ=`. It starts from the `environ` kwarg (if given and not `None`), otherwise from `dict(os.environ)`. It then applies `runner.env`, then the invoke `env`, then removes keys whose value is `None`. Caller mappings and `os.environ` are never modified. |
| `isolation(env=...)` in context mode | Does not touch `os.environ`. Stream, prompt and colour isolation are unchanged. |
| Ordering | The explicit envvar is checked before the auto name. For a sequence envvar, the first non-empty value wins. `allow_from_autoenv=False` still disables the auto name. |
| Precedence | Command line > environ > `default_map` > default. An environ value reports `ParameterSource.ENVIRONMENT`. `""` falls through to `default_map` or the default. |
| `prompt=True` | No prompt if the value comes from environ (source `ENVIRONMENT`). If absent, the prompt happens as usual. |
| Deprecated option set via environ | stderr gets `DeprecationWarning: The option 'name' is deprecated.`, with ` <reason>` appended if a reason was given. |
| Value processing | Non-bool flags match `flag_value`, else use bool parsing, else count as unset. `multiple`/`nargs` values are split as usual. Bad values raise the usual `BadParameter`, e.g. `'abc' is not a valid integer.` |
| Subcommands, nested groups, chain mode, `ctx.invoke(cmd)` | Inherit the mapping. `ctx.invoke` still ignores the invoked command's `context_settings` and fills parameters from defaults only. |
| Subcommand `context_settings={"environ": m2}` | Uses `m2` for itself and its descendants, with no merging. An `environ` passed to `main`/`make_context` beats the root's `context_settings["environ"]`. |
| Shell completion | Parameter values (`ctx.params`) come from environ. `_{PROG}_COMPLETE` and `COMP_WORDS`/`COMP_CWORD` are read only from `os.environ`, so `_ROOT_COMPLETE` placed in a context-mode runner's `env` or in an `environ` extra does not trigger completion. |
| Help, `[env var: NAME]`, `(env var: 'NAME')` hints, usage, `to_info_dict()` | Byte-identical with or without environ. No `environ` key in any info dict. |
| Existing `Context`/`CliRunner` params | Keep their positions and defaults. Inheritance of `obj`, `default_map`, `auto_envvar_prefix` and other settings is unchanged. |

## Example

```python
@click.command()
@click.option("--port", type=int, envvar="PORT")
def serve(port): pass

result = CliRunner().invoke(serve, [], environ={"PORT": "abc"})
# exit_code == 2, output:
# Usage: serve [OPTIONS]
# Try 'serve --help' for help.
#
# Error: Invalid value for '--port': 'abc' is not a valid integer.
```
