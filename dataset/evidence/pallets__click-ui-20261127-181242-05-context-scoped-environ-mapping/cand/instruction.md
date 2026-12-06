# Context-level environment mapping for envvar resolution

## Background

Click reads parameter environment variables directly from `os.environ`. This makes it hard to run a CLI against an alternate environment, for example when embedding a CLI in a server, running commands concurrently, or testing without mutating process-global state. `CliRunner` currently patches `os.environ` for every invocation.

This change adds an `environ` mapping to `Context`. When it is set, every parameter envvar lookup in that context, and in all child contexts, reads from that mapping. `CliRunner` gains a mode that uses this mapping instead of patching `os.environ`.

## Public interface

```python
class Context:
    def __init__(
        self,
        command: Command,
        parent: Context | None = None,
        ...,                       # all existing parameters, unchanged order
        show_default: bool | None = None,
        environ: collections.abc.Mapping[str, str] | None = None,  # new, last
    ) -> None: ...

    environ: collections.abc.Mapping[str, str] | None   # new attribute

def get_current_environ() -> collections.abc.Mapping[str, str]: ...

class CliRunner:
    def __init__(
        self,
        charset: str = "utf-8",
        env: Mapping[str, str | None] | None = None,
        echo_stdin: bool = False,
        catch_exceptions: bool = True,
        capture: CaptureMode = "sys",
        env_mode: typing.Literal["os", "context"] = "os",  # new, last
    ) -> None: ...

    env_mode: typing.Literal["os", "context"]           # new attribute
```

- `get_current_environ` can be imported from `click` and from `click.globals`.
- `CliRunner` stays in `click.testing`.
- The `environ` setting can be supplied in three ways:
  - `Context(..., environ=m)`
  - `context_settings={"environ": m}` on a command or group
  - as an extra keyword to `Command.main(...)`, `Command.make_context(...)` or `CliRunner.invoke(...)`, which is forwarded to `main`

## Behaviour

1. `Context.environ` stores the given mapping object as-is. It is not copied. `ctx.environ is m` holds, and later changes to `m` are visible to later lookups.
2. Inheritance works as follows:
   - If `environ` is `None` and `parent` is not `None`, then `ctx.environ is parent.environ`.
   - If `environ` is `None` and there is no parent, `ctx.environ` is `None`.
   - An empty mapping `{}` is not `None`. It is used as-is, so every lookup in it finds nothing.
3. When `ctx.environ is not None`, all parameter envvar lookups for that context read only from `ctx.environ`. A variable present only in `os.environ` is ignored. This applies to:
   - explicit `envvar` names on options and arguments;
   - the automatic `{auto_envvar_prefix}_{NAME}` name for options.
4. When `ctx.environ is None`, lookups read `os.environ` at lookup time, exactly as today.
5. In either source, a missing key and a value of `""` both count as unset.
6. `get_current_environ()` returns:
   - the active context's `environ` object (by identity) when there is an active context and its `environ` is not `None`;
   - otherwise the `os.environ` object itself, including when no context is active.
7. `CliRunner(env_mode=...)` accepts only `"os"` and `"context"`. Any other value raises `ValueError` with the message `env_mode=<repr> is not valid. Choose from 'os' or 'context'.`. For example, `env_mode='x'` gives `env_mode='x' is not valid. Choose from 'os' or 'context'.`
8. With `env_mode="os"` (the default), behaviour is unchanged. An `environ=` extra passed to `invoke` is forwarded to `main` like any other extra.
9. With `env_mode="context"`, `invoke` builds a new `dict` and passes it to `main` as `environ=`:
   1. Start from the `environ` keyword given to `invoke`, if present and not `None`. Otherwise start from `dict(os.environ)`.
   2. Update it with `runner.env`.
   3. Update it with the `env` argument of `invoke`.
   4. Wherever a value is `None`, remove that key. Removing an absent key is a no-op.

   The caller's mapping is never mutated. `os.environ` is never modified during or after the invocation.
10. With `env_mode="context"`, `CliRunner.isolation(env=...)` does not modify `os.environ`. Its stream, prompt and colour isolation is unchanged.

## Interaction with existing features

1. **Envvar ordering.** The explicit `envvar` is checked before the auto-prefix name. For a sequence `envvar`, the first non-empty value wins. `allow_from_autoenv=False` still disables the auto name.
2. **Value precedence.** Command line beats environ, environ beats `default_map`, and `default_map` beats the parameter default.
   - A value taken from environ reports `ParameterSource.ENVIRONMENT`.
   - An environ value of `""` falls through to `default_map` or the default.
3. **Prompts.** An option with `prompt=True` whose value comes from environ is not prompted for, and its source is `ENVIRONMENT`. If the variable is absent from environ, the prompt happens as usual.
4. **Deprecated parameters.** A deprecated option whose value comes from environ prints `DeprecationWarning: The option 'NAME' is deprecated.` to stderr. If the option has a deprecation reason, the reason is appended exactly as today.
5. **Value processing.** Environ values go through the same processing as `os.environ` values:
   - Non-boolean flags match `flag_value` or are parsed with `str_to_bool`. An unrecognized value counts as unset.
   - `multiple` and `nargs>1` values are split with the type's `split_envvar_value`.
   - Conversion errors produce the usual `BadParameter` message, which quotes the environ value.
6. **Context inheritance.** Inheritance covers:
   - non-chained subcommands;
   - nested groups;
   - chain-mode sub-contexts;
   - the sub-context created by `Context.invoke(command)`.

   `Context.invoke(command)` still does not apply the invoked command's `context_settings` and still fills missing parameters from defaults only, not from envvars.
7. **`context_settings` precedence.** A subcommand with `context_settings={"environ": m2}` uses `m2` for itself and its descendants. There is no merging with the parent's mapping. An `environ=` passed to `main` or as a `make_context` extra beats the root command's own `context_settings["environ"]`.
8. **Shell completion.**
   - Completion contexts are built from the `main` extras. Parameter values resolved during completion, such as `ctx.params` seen by a custom `shell_complete` function, are read from environ.
   - The completion instruction variable (`_{PROG}_COMPLETE` or `complete_var`) and the shell variables (`COMP_WORDS`, `COMP_CWORD` and so on) are still read only from `os.environ`.
   - Consequently, with `env_mode="context"`, putting `_ROOT_COMPLETE` in the runner's `env` does not trigger completion.
9. **Help and introspection.** These are identical with or without environ:
   - `[env var: NAME]` help text;
   - error hints, including `(env var: 'NAME')`;
   - usage lines;
   - `to_info_dict()` of `Context`, `Command` and `Parameter`, none of which contains an `environ` key.

## Examples

```python
import click

@click.command()
@click.option("--name", envvar="APP_NAME", default="world")
@click.pass_context
def hello(ctx, name):
    click.echo(f"Hello {name}! ({ctx.get_parameter_source('name').name})")

hello.main([], environ={"APP_NAME": "Ada"}, standalone_mode=False)
hello.main([], environ={}, standalone_mode=False)
```

Output, regardless of `os.environ["APP_NAME"]`:

```
Hello Ada! (ENVIRONMENT)
Hello world! (DEFAULT)
```

```python
import os
import click
from click.testing import CliRunner

@click.group(context_settings={"auto_envvar_prefix": "TOOL"})
def cli():
    pass

@cli.command()
@click.option("--level", type=int, default=1)
def run(level):
    click.echo(f"level={level}")
    click.echo(click.get_current_environ().get("TOOL_RUN_LEVEL"))
    click.echo(os.environ.get("TOOL_RUN_LEVEL"))

result = CliRunner(env_mode="context").invoke(cli, ["run"], env={"TOOL_RUN_LEVEL": "5"})
assert result.output == "level=5\n5\nNone\n"
```

```python
@click.command()
@click.option("--port", type=int, envvar="PORT")
def serve(port):
    pass

result = CliRunner().invoke(serve, [], environ={"PORT": "abc"})
assert result.exit_code == 2
assert result.output == (
    "Usage: serve [OPTIONS]\n"
    "Try 'serve --help' for help.\n\n"
    "Error: Invalid value for '--port': 'abc' is not a valid integer.\n"
)
```

```python
import os
import click

assert click.get_current_environ() is os.environ
```

## Compatibility

1. Without a configured environ, envvar resolution reads `os.environ` live at lookup time, not a snapshot taken at `Context` creation. `monkeypatch.setenv` and `CliRunner(env=...)` keep working.
2. Empty-string values remain unset. A sequence `envvar` still returns the first non-empty value.
3. An explicit `Parameter.envvar` still wins over the `auto_envvar_prefix`-derived name.
4. `CliRunner` with the default `env_mode="os"` still patches `os.environ`, deletes keys mapped to `None`, and restores the original environment afterwards.
5. `to_info_dict()` output of `Context`, `Command` and `Parameter` is unchanged and has no `environ` key.
6. Help pages, `[env var: ...]` text and error hints are byte-identical.
7. Shell completion triggered via `CliRunner(env={"_ROOT_COMPLETE": ...})` in the default mode keeps working.
8. Non-boolean flag envvar parsing keeps its current results: a `flag_value` match, `str_to_bool`, and unset for unrecognized values. `multiple` and `nargs` splitting is also unchanged.
9. All existing `Context.__init__` and `CliRunner.__init__` parameters keep their positions and defaults. Inheritance of `obj`, `default_map`, `auto_envvar_prefix` and the other settings is unaffected.
