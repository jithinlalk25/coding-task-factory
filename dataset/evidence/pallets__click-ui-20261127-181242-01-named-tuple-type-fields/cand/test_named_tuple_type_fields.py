import pytest

import click


def named_size():
    return click.Tuple([int, int], names=["width", "height"])


# Public interface
def test_public_names_importable():
    assert click.types.Tuple is click.Tuple
    assert click.exceptions.BadParameter is click.BadParameter


# Behaviour 1
def test_names_default_none():
    assert click.Tuple([int, int]).names is None


# Behaviour 1
def test_names_stored_as_tuple_in_order():
    t = click.Tuple([int, str, float], names=["width", "label", "ratio"])
    assert type(t.names) is tuple
    assert t.names == ("width", "label", "ratio")


# Behaviour 1
@pytest.mark.parametrize(
    ("types", "names"),
    [
        ([int, int], ["width"]),
        ([int], ["width", "height"]),
        ([int, int], ["width", "width"]),
        ([int, int], ["width", 1]),
        ([int, int], ["width", "my-height"]),
        ([int, int], ["width", "2nd"]),
        ([int, int], ["width", "class"]),
        ([int, int], ["width", "None"]),
        ([int, int], ["width", "_height"]),
    ],
)
def test_invalid_names_raise_value_error(types, names):
    with pytest.raises(ValueError):
        click.Tuple(types, names=names)


# Behaviour 2
def test_converted_value_is_named_tuple():
    t = named_size()
    v = t.convert(["3", "4"], None, None)
    assert type(v).__name__ == "Tuple"
    assert isinstance(v, tuple)
    assert type(v) is not tuple
    assert v._fields == ("width", "height")
    assert v == (3, 4)
    assert v.width == 3
    assert v.height == 4


# Behaviour 2
def test_named_tuple_class_shared_per_instance(runner):
    seen = []

    @click.command()
    @click.option("--size", type=named_size())
    def cli(size):
        seen.append(size)

    r1 = runner.invoke(cli, ["--size", "1", "2"])
    r2 = runner.invoke(cli, ["--size", "3", "4"])
    assert r1.exit_code == 0 and r2.exit_code == 0
    assert type(seen[0]) is type(seen[1])
    t = named_size()
    a = t.convert(["1", "2"], None, None)
    b = t(["5", "6"])
    assert type(a) is type(b)


# Behaviour 3
def test_get_metavar_named_and_unnamed():
    t = click.Tuple([int, str], names=["count", "Label"])
    ctx = click.Context(click.Command("cli"))
    opt = click.Option(["--size"], type=t)
    arg = click.Argument(["size"], type=t)
    assert t.get_metavar(opt, ctx) == "COUNT LABEL"
    assert t.get_metavar(arg, ctx) == "COUNT LABEL"
    plain = click.Tuple([int, int])
    assert plain.get_metavar(click.Option(["--x"], type=plain), ctx) is None


# Behaviour 3
def test_name_unchanged_by_names():
    assert named_size().name == "<integer integer>"
    assert click.Tuple([int, str], names=["a", "b"]).name == "<integer text>"


# Behaviour 4
@pytest.mark.parametrize(
    ("value", "hint"),
    [(["3", "x"], "HEIGHT"), (["x", "4"], "WIDTH"), (["x", "y"], "WIDTH")],
)
def test_field_error_labelled_left_to_right(value, hint):
    t = named_size()
    with pytest.raises(click.BadParameter) as excinfo:
        t.convert(value, None, None)
    assert excinfo.value.field_hint == hint
    bad = value[0] if hint == "WIDTH" else value[1]
    assert excinfo.value.format_message() == (
        f"Invalid value ({hint}): {bad!r} is not a valid integer."
    )


# Behaviour 4
def test_field_error_same_exception_previous_hint_replaced_and_stops():
    raised = []
    calls = []

    class Strict(click.ParamType):
        name = "strict"

        def convert(self, value, param, ctx):
            e = click.BadParameter("nope", field_hint="OLD")
            raised.append(e)
            raise e

    class Recorder(click.ParamType):
        name = "recorder"

        def convert(self, value, param, ctx):
            calls.append(value)
            return value

    t = click.Tuple([int, Strict(), Recorder()], names=["a", "b", "c"])
    with pytest.raises(click.BadParameter) as excinfo:
        t.convert(["1", "z", "q"], None, None)
    assert excinfo.value is raised[0]
    assert excinfo.value.field_hint == "B"
    assert excinfo.value.format_message() == "Invalid value (B): nope"
    assert calls == []


# Behaviour 4
def test_non_bad_parameter_exception_propagates_unchanged():
    err = RuntimeError("boom")

    class Boom(click.ParamType):
        name = "boom"

        def convert(self, value, param, ctx):
            raise err

    t = click.Tuple([int, Boom()], names=["a", "b"])
    with pytest.raises(RuntimeError) as excinfo:
        t.convert(["1", "2"], None, None)
    assert excinfo.value is err


# Behaviour 4
def test_unnamed_tuple_never_sets_field_hint():
    t = click.Tuple([int, int])
    with pytest.raises(click.BadParameter) as excinfo:
        t.convert(["1", "x"], None, None)
    assert excinfo.value.field_hint is None
    assert excinfo.value.format_message() == "Invalid value: 'x' is not a valid integer."


# Behaviour 5
def test_count_check_before_conversion_and_unlabelled():
    calls = []

    class Recorder(click.ParamType):
        name = "recorder"

        def convert(self, value, param, ctx):
            calls.append(value)
            return value

    t = click.Tuple([Recorder(), int], names=["width", "height"])
    with pytest.raises(click.BadParameter) as excinfo:
        t.convert(["x", "y", "z"], None, None)
    assert excinfo.value.format_message() == (
        "Invalid value: 2 values are required, but 3 were given."
    )
    assert not excinfo.value.field_hint
    assert calls == []
    with pytest.raises(click.BadParameter) as excinfo:
        named_size().convert(["x"], None, None)
    assert excinfo.value.format_message() == (
        "Invalid value: 2 values are required, but 1 was given."
    )
    assert not excinfo.value.field_hint


# Behaviour 6
@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"param_hint": "'--x'", "field_hint": "Y"}, "Invalid value for '--x' (Y): bad"),
        (
            {"param_hint": ["--a", "--b"], "field_hint": "Y"},
            "Invalid value for '--a' / '--b' (Y): bad",
        ),
        ({"field_hint": "Y"}, "Invalid value (Y): bad"),
        ({"param_hint": "'--x'", "field_hint": None}, "Invalid value for '--x': bad"),
        ({"param_hint": "'--x'", "field_hint": ""}, "Invalid value for '--x': bad"),
        ({"field_hint": ""}, "Invalid value: bad"),
        ({"field_hint": None}, "Invalid value: bad"),
    ],
)
def test_bad_parameter_format_message_with_field_hint(kwargs, expected):
    e = click.BadParameter("bad", **kwargs)
    assert e.format_message() == expected


# Behaviour 6
def test_bad_parameter_field_hint_with_param_derived_hint():
    e = click.BadParameter("bad", param=click.Option(["--x"]), field_hint="Y")
    assert e.format_message() == "Invalid value for '--x' (Y): bad"


# Behaviour 7
def test_missing_parameter_unchanged(runner):
    opt = click.Option(["--size"], type=named_size(), required=True)
    e = click.MissingParameter(param=opt)
    assert e.field_hint is None
    assert e.format_message() == "Missing option '--size'."

    @click.command()
    @click.option("--size", type=named_size(), required=True)
    def cli(size):
        pass

    r = runner.invoke(cli, [])
    assert r.exit_code == 2
    assert r.output == (
        "Usage: cli [OPTIONS]\nTry 'cli --help' for help.\n\n"
        "Error: Missing option '--size'.\n"
    )


# Interaction 1
@pytest.mark.parametrize("multiple", [False, True])
def test_option_metavar_named(runner, multiple):
    @click.command()
    @click.option("--size", type=named_size(), multiple=multiple)
    def cli(size):
        pass

    r = runner.invoke(cli, ["--help"], terminal_width=120)
    assert r.exit_code == 0
    assert "  --size WIDTH HEIGHT" in r.output.splitlines()
    assert "WIDTH HEIGHT..." not in r.output


# Interaction 1
def test_option_metavar_unnamed(runner):
    @click.command()
    @click.option("--size", type=click.Tuple([int, int]))
    def cli(size):
        pass

    r = runner.invoke(cli, ["--help"], terminal_width=120)
    assert "  --size <INTEGER INTEGER>..." in r.output.splitlines()


# Interaction 2
@pytest.mark.parametrize(
    ("kwargs", "usage"),
    [
        ({}, "Usage: cli [OPTIONS] WIDTH HEIGHT"),
        ({"default": (1, 2)}, "Usage: cli [OPTIONS] [WIDTH HEIGHT]"),
        ({"default": (1, 2), "deprecated": True}, "Usage: cli [OPTIONS] [WIDTH HEIGHT!]"),
    ],
)
def test_argument_metavar_usage(runner, kwargs, usage):
    @click.command()
    @click.argument("size", type=named_size(), **kwargs)
    def cli(size):
        pass

    r = runner.invoke(cli, ["--help"], terminal_width=120)
    assert r.exit_code == 0
    assert usage in r.output.splitlines()
    assert "..." not in r.output.splitlines()[0]


# Interaction 2
def test_argument_metavar_positional_section_and_human_name(runner):
    @click.command()
    @click.argument("size", type=named_size(), help="The size.")
    def cli(size):
        pass

    r = runner.invoke(cli, ["--help"], terminal_width=120)
    lines = r.output.splitlines()
    assert "Positional arguments:" in lines
    assert any(
        line.strip().startswith("WIDTH HEIGHT") and "The size." in line
        for line in lines
    )
    assert "WIDTH HEIGHT..." not in r.output
    assert click.Argument(["size"], type=named_size()).human_readable_name == "SIZE"


# Interaction 2, Interaction 5
def test_argument_error_hint(runner):
    @click.command()
    @click.argument("size", type=named_size())
    def cli(size):
        pass

    r = runner.invoke(cli, ["3", "x"], terminal_width=120)
    assert r.exit_code == 2
    assert (
        "Error: Invalid value for 'WIDTH HEIGHT' (HEIGHT): 'x' is not a valid integer."
        in r.output
    )


# Interaction 3
@pytest.mark.parametrize("names", [None, ["width", "height"]])
def test_explicit_metavar_verbatim(runner, names):
    @click.command()
    @click.option("--size", type=click.Tuple([int, int], names=names), metavar="DIMS")
    def opt_cli(size):
        pass

    r = runner.invoke(opt_cli, ["--help"], terminal_width=120)
    assert "  --size DIMS" in r.output.splitlines()

    @click.command()
    @click.argument("size", type=click.Tuple([int, int], names=names), metavar="DIMS")
    def cli(size):
        pass

    r = runner.invoke(cli, ["--help"], terminal_width=120)
    assert "Usage: cli [OPTIONS] DIMS" in r.output.splitlines()
    r = runner.invoke(cli, ["3", "x"], terminal_width=120)
    assert r.exit_code == 2
    label = " (HEIGHT)" if names else ""
    assert (
        f"Error: Invalid value for 'DIMS'{label}: 'x' is not a valid integer."
        in r.output
    )


# Interaction 5
@pytest.mark.parametrize(
    ("args", "label", "bad"),
    [
        (["--size", "3", "x"], "HEIGHT", "x"),
        (["--size", "y", "4"], "WIDTH", "y"),
    ],
)
def test_option_error_output(runner, args, label, bad):
    @click.command()
    @click.option("--size", type=named_size())
    def cli(size):
        pass

    r = runner.invoke(cli, args)
    assert r.exit_code == 2
    assert (
        f"Error: Invalid value for '--size' ({label}): '{bad}' is not a valid integer."
        in r.output
    )


# Interaction 5
def test_option_error_with_show_envvar(runner):
    @click.command()
    @click.option("--size", type=named_size(), envvar="SIZE", show_envvar=True)
    def cli(size):
        pass

    r = runner.invoke(cli, ["--size", "3", "x"])
    assert r.exit_code == 2
    assert (
        "Error: Invalid value for '--size' (env var: 'SIZE') (HEIGHT): "
        "'x' is not a valid integer." in r.output
    )


# Interaction 6
def test_envvar_source(runner):
    seen = []

    @click.command()
    @click.option("--size", type=named_size(), envvar="SIZE")
    def cli(size):
        seen.append(size)

    r = runner.invoke(cli, [], env={"SIZE": " 3   4 "})
    assert r.exit_code == 0
    assert seen[0]._fields == ("width", "height")
    assert seen[0] == (3, 4)

    r = runner.invoke(cli, [], env={"SIZE": "3 x"})
    assert r.exit_code == 2
    assert (
        "Error: Invalid value for '--size' (HEIGHT): 'x' is not a valid integer."
        in r.output
    )

    r = runner.invoke(cli, [], env={"SIZE": "3"})
    assert r.exit_code == 2
    assert (
        "Error: Invalid value for '--size': 2 values are required, but 1 was given."
        in r.output
    )


# Interaction 6
@pytest.mark.parametrize("good", ["3 4", ["3", "4"]])
def test_default_map_source_success(runner, good):
    seen = []

    @click.command()
    @click.option("--size", type=named_size())
    def cli(size):
        seen.append(size)

    r = runner.invoke(cli, [], default_map={"size": good})
    assert r.exit_code == 0
    assert seen[0]._fields == ("width", "height")
    assert seen[0] == (3, 4)


# Interaction 6
@pytest.mark.parametrize("bad", ["3 x", ["3", "x"]])
def test_default_map_source_failure(runner, bad):
    @click.command()
    @click.option("--size", type=named_size())
    def cli(size):
        pass

    r = runner.invoke(cli, [], default_map={"size": bad})
    assert r.exit_code == 2
    assert (
        "Error: Invalid value for '--size' (HEIGHT): 'x' is not a valid integer."
        in r.output
    )


# Interaction 6
@pytest.mark.parametrize("default", [(3, 4), [3, 4], ("3", "4")])
def test_parameter_default_source(runner, default):
    seen = []

    @click.command()
    @click.option("--size", type=named_size(), default=default)
    def cli(size):
        seen.append(size)

    r = runner.invoke(cli, [])
    assert r.exit_code == 0
    assert seen[0]._fields == ("width", "height")
    assert seen[0] == (3, 4)
    assert seen[0].height == 4


# Interaction 6
def test_parameter_default_failure(runner):
    @click.command()
    @click.option("--size", type=named_size(), default=("3", "x"))
    def cli(size):
        pass

    r = runner.invoke(cli, [])
    assert r.exit_code == 2
    assert (
        "Error: Invalid value for '--size' (HEIGHT): 'x' is not a valid integer."
        in r.output
    )


# Interaction 6
def test_context_invoke_defaults(runner):
    seen = []

    @click.command()
    @click.option("--size", type=named_size(), default=(3, 4))
    def other(size):
        seen.append(size)

    @click.command()
    @click.pass_context
    def cli(ctx):
        ctx.invoke(other)

    r = runner.invoke(cli, [])
    assert r.exit_code == 0
    assert seen[0]._fields == ("width", "height")
    assert seen[0] == (3, 4)


# Interaction 6
def test_context_invoke_defaults_failure(runner):
    @click.command()
    @click.option("--size", type=named_size(), default=("3", "x"))
    def other(size):
        pass

    @click.command()
    @click.pass_context
    def cli(ctx):
        ctx.invoke(other)

    r = runner.invoke(cli, [])
    assert r.exit_code == 2
    assert (
        "Error: Invalid value for '--size' (HEIGHT): 'x' is not a valid integer."
        in r.output
    )


# Interaction 7
def test_multiple_occurrences(runner):
    seen = []

    @click.command()
    @click.option("--size", type=named_size(), multiple=True)
    def cli(size):
        seen.append(size)

    r = runner.invoke(cli, ["--size", "1", "2", "--size", "3", "4"])
    assert r.exit_code == 0
    value = seen[0]
    assert isinstance(value, tuple)
    assert len(value) == 2
    assert value[0]._fields == ("width", "height")
    assert value[1]._fields == ("width", "height")
    assert value == ((1, 2), (3, 4))
    assert value[1].width == 3

    r = runner.invoke(cli, ["--size", "1", "2", "--size", "3", "x"])
    assert r.exit_code == 2
    assert (
        "Error: Invalid value for '--size' (HEIGHT): 'x' is not a valid integer."
        in r.output
    )
    r = runner.invoke(cli, ["--size", "z", "2", "--size", "3", "4"])
    assert r.exit_code == 2
    assert (
        "Error: Invalid value for '--size' (WIDTH): 'z' is not a valid integer."
        in r.output
    )


# Interaction 8
def test_callback_receives_named_tuple_and_unlabelled_error(runner):
    seen = []

    def cb(ctx, param, value):
        seen.append(value)
        if value is not None and value.width > 10:
            raise click.BadParameter("too big")
        return value

    @click.command()
    @click.option("--size", type=named_size(), callback=cb)
    def cli(size):
        pass

    r = runner.invoke(cli, ["--size", "3", "4"])
    assert r.exit_code == 0
    assert seen[0]._fields == ("width", "height")
    assert seen[0] == (3, 4)

    r = runner.invoke(cli, ["--size", "30", "4"])
    assert r.exit_code == 2
    assert "Error: Invalid value for '--size': too big" in r.output
    assert "(WIDTH)" not in r.output
    assert "(HEIGHT)" not in r.output


# Interaction 8
def test_callback_user_field_hint(runner):
    def cb(ctx, param, value):
        raise click.BadParameter("too big", field_hint="X")

    @click.command()
    @click.option("--size", type=named_size(), callback=cb)
    def cli(size):
        pass

    r = runner.invoke(cli, ["--size", "3", "4"])
    assert r.exit_code == 2
    assert "Error: Invalid value for '--size' (X): too big" in r.output
    e = click.BadParameter("msg", field_hint="X")
    assert e.field_hint == "X"
    assert (
        click.BadParameter("msg", param_hint="'--s'", field_hint="X").format_message()
        == "Invalid value for '--s' (X): msg"
    )


# Interaction 9
@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"default": (1, 2)}, "[default: width=1, height=2]"),
        ({"default": [1, 2]}, "[default: width=1, height=2]"),
        (
            {"default": [(1, 2), (3, 4)], "multiple": True},
            "[default: (width=1, height=2), (width=3, height=4)]",
        ),
        (
            {"default": [[1, 2], (3, 4)], "multiple": True},
            "[default: (width=1, height=2), (width=3, height=4)]",
        ),
        ({"default": (1, 2, 3)}, "[default: 1, 2, 3]"),
        (
            {"default": [(1, 2), (3,)], "multiple": True},
            "[default: (1, 2), (3,)]",
        ),
        ({"default": lambda: (1, 2)}, "[default: (dynamic)]"),
    ],
)
def test_help_default_display(runner, kwargs, expected):
    @click.command()
    @click.option("--size", type=named_size(), show_default=True, **kwargs)
    def cli(size):
        pass

    r = runner.invoke(cli, ["--help"], terminal_width=120)
    assert r.exit_code == 0
    assert expected in r.output


# Interaction 9
def test_help_default_string_show_default(runner):
    @click.command()
    @click.option("--size", type=named_size(), default=(1, 2), show_default="computed")
    def cli(size):
        pass

    r = runner.invoke(cli, ["--help"], terminal_width=120)
    assert "[default: (computed)]" in r.output
    assert "width=1" not in r.output


# Interaction 10
def test_info_dict_names():
    d = named_size().to_info_dict()
    assert d["names"] == ["width", "height"]
    assert isinstance(d["names"], list)
    assert "names" not in click.Tuple([int, int]).to_info_dict()
    assert click.Tuple([int, int]).to_info_dict() == {
        "types": [
            {"param_type": "Int", "name": "integer"},
            {"param_type": "Int", "name": "integer"},
        ],
        "param_type": "Tuple",
        "name": "<integer integer>",
    }


# Compatibility 10
def test_python_tuple_literal_is_unnamed():
    opt = click.Option(["--s"], type=(int, int))
    assert isinstance(opt.type, click.Tuple)
    assert opt.type.names is None


# Example 1
def test_example_value_and_help(runner):
    @click.command()
    @click.option("--size", type=named_size(), default=(1, 2), show_default=True)
    def cli(size):
        click.echo(f"{size.width} {size.height} {size._fields} {size == (3, 4)}")

    r = runner.invoke(cli, ["--size", "3", "4"], terminal_width=80)
    assert r.exit_code == 0
    assert r.output == "3 4 ('width', 'height') True\n"

    r = runner.invoke(cli, ["--help"], terminal_width=80)
    assert r.exit_code == 0
    lines = r.output.splitlines()
    assert "Usage: cli [OPTIONS]" in lines
    assert "  --size WIDTH HEIGHT  [default: width=1, height=2]" in lines
    assert "  --help               Show this message and exit." in lines

    r = runner.invoke(cli, ["--size", "3", "x"], terminal_width=80)
    assert r.exit_code == 2
    assert r.output == (
        "Usage: cli [OPTIONS]\n"
        "Try 'cli --help' for help.\n"
        "\n"
        "Error: Invalid value for '--size' (HEIGHT): 'x' is not a valid integer.\n"
    )


# Example 2, Interaction 4
def test_example_arguments_and_nested_usage(runner):
    @click.group()
    @click.argument("size", type=named_size())
    def cli(size):
        pass

    @cli.command()
    def sub():
        pass

    r = runner.invoke(cli, ["3", "4", "sub", "--help"], terminal_width=80)
    assert r.exit_code == 0
    lines = r.output.splitlines()
    assert "Usage: cli WIDTH HEIGHT sub [OPTIONS]" in lines
    assert "  --help  Show this message and exit." in lines

    r = runner.invoke(cli, ["3", "x", "sub"], terminal_width=80)
    assert r.exit_code == 2
    assert r.output == (
        "Usage: cli [OPTIONS] WIDTH HEIGHT COMMAND [ARGS]...\n"
        "Try 'cli --help' for help.\n"
        "\n"
        "Error: Invalid value for 'WIDTH HEIGHT' (HEIGHT): 'x' is not a valid integer.\n"
    )


# Example 3
def test_example_direct_api():
    t = click.Tuple([int, str], names=["count", "label"])
    assert t.to_info_dict() == {
        "types": [
            {"param_type": "Int", "name": "integer"},
            {"param_type": "String", "name": "text"},
        ],
        "param_type": "Tuple",
        "name": "<integer text>",
        "names": ["count", "label"],
    }
    with pytest.raises(click.BadParameter) as excinfo:
        t.convert(["x", "a"], None, None)
    assert excinfo.value.field_hint == "COUNT"
    assert (
        excinfo.value.format_message()
        == "Invalid value (COUNT): 'x' is not a valid integer."
    )
    assert (
        click.BadParameter("bad", param_hint="'--x'", field_hint="Y").format_message()
        == "Invalid value for '--x' (Y): bad"
    )


# Existing behaviour guards


def test_guard_unnamed_option_metavar(runner):
    @click.command()
    @click.option("--size", type=click.Tuple([int, int]))
    @click.option("--pair", type=(int, int))
    def cli(size, pair):
        pass

    r = runner.invoke(cli, ["--help"], terminal_width=120)
    lines = r.output.splitlines()
    assert "  --size <INTEGER INTEGER>..." in lines
    assert "  --pair <INTEGER INTEGER>..." in lines


def test_guard_unnamed_argument_metavar(runner):
    @click.command()
    @click.argument("size", type=click.Tuple([int, int]))
    def cli(size):
        pass

    r = runner.invoke(cli, ["--help"], terminal_width=120)
    assert "Usage: cli [OPTIONS] SIZE..." in r.output.splitlines()

    @click.command()
    @click.argument("size", type=click.Tuple([int, int]), default=(1, 2))
    def cli2(size):
        pass

    r = runner.invoke(cli2, ["--help"], terminal_width=120)
    assert "Usage: cli2 [OPTIONS] [SIZE]..." in r.output.splitlines()
    assert click.Argument(["size"], type=click.Tuple([int, int])).human_readable_name == "SIZE"


def test_guard_unnamed_value_plain_tuple(runner):
    seen = []

    @click.command()
    @click.option("--size", type=click.Tuple([int, int]))
    @click.option("--pair", type=(int, str))
    def cli(size, pair):
        seen.append((size, pair))

    r = runner.invoke(cli, ["--size", "3", "4", "--pair", "1", "a"])
    assert r.exit_code == 0
    size, pair = seen[0]
    assert type(size) is tuple
    assert size == (3, 4)
    assert type(pair) is tuple
    assert pair == (1, "a")
    assert type(click.Tuple([int, int]).convert(["1", "2"], None, None)) is tuple


@pytest.mark.parametrize(
    ("factory", "expected"),
    [
        (lambda: click.BadParameter("m"), "Invalid value: m"),
        (lambda: click.BadParameter("m", param_hint="'--x'"), "Invalid value for '--x': m"),
        (lambda: click.BadParameter("m", None, None, "'--x'"), "Invalid value for '--x': m"),
        (
            lambda: click.BadParameter("m", param_hint=["--a", "--b"]),
            "Invalid value for '--a' / '--b': m",
        ),
        (
            lambda: click.BadParameter("m", param=click.Option(["--x"])),
            "Invalid value for '--x': m",
        ),
    ],
)
def test_guard_bad_parameter_format(factory, expected):
    assert factory().format_message() == expected


def test_guard_show_envvar_error_hint(runner):
    @click.command()
    @click.option(
        "--size", type=click.Tuple([int, int]), envvar="SIZE", show_envvar=True
    )
    def cli(size):
        pass

    r = runner.invoke(cli, ["--size", "3", "x"])
    assert r.exit_code == 2
    assert (
        "Error: Invalid value for '--size' (env var: 'SIZE'): "
        "'x' is not a valid integer." in r.output
    )


def test_guard_count_error(runner):
    @click.command()
    @click.option("--size", type=click.Tuple([int, int]), envvar="SIZE")
    def cli(size):
        pass

    r = runner.invoke(cli, [], env={"SIZE": "3"})
    assert r.exit_code == 2
    assert (
        "Error: Invalid value for '--size': 2 values are required, but 1 was given."
        in r.output
    )
    with pytest.raises(click.BadParameter) as excinfo:
        click.Tuple([int, int]).convert(["1", "2", "3"], None, None)
    assert excinfo.value.format_message() == (
        "Invalid value: 2 values are required, but 3 were given."
    )


def test_guard_info_dict_unnamed():
    assert click.Tuple([int, str]).to_info_dict() == {
        "types": [
            {"param_type": "Int", "name": "integer"},
            {"param_type": "String", "name": "text"},
        ],
        "param_type": "Tuple",
        "name": "<integer text>",
    }


def test_guard_unnamed_help_defaults(runner):
    @click.command()
    @click.option("--size", type=click.Tuple([int, int]), default=(1, 2), show_default=True)
    @click.option(
        "--many",
        type=click.Tuple([int, int]),
        multiple=True,
        default=[(1, 2), (3, 4)],
        show_default=True,
    )
    def cli(size, many):
        pass

    r = runner.invoke(cli, ["--help"], terminal_width=120)
    assert r.exit_code == 0
    assert "[default: 1, 2]" in r.output
    assert "[default: (1, 2), (3, 4)]" in r.output


@pytest.mark.parametrize(
    ("factory", "kwargs", "expected"),
    [
        (lambda: click.Choice(["a", "b"]), {}, "Usage: cli [OPTIONS] {a|b}"),
        (lambda: click.Choice(["a", "b"]), {"default": "a"}, "Usage: cli [OPTIONS] [a|b]"),
        (lambda: click.DateTime(["%Y-%m-%d"]), {}, "Usage: cli [OPTIONS] [%Y-%m-%d]"),
        (
            lambda: click.DateTime(["%Y-%m-%d"]),
            {"default": "2020-01-01"},
            "Usage: cli [OPTIONS] [%Y-%m-%d]",
        ),
    ],
)
def test_guard_choice_datetime_argument_metavar(runner, factory, kwargs, expected):
    @click.command()
    @click.argument("value", type=factory(), **kwargs)
    def cli(value):
        pass

    r = runner.invoke(cli, ["--help"], terminal_width=120)
    assert r.exit_code == 0
    assert expected in r.output.splitlines()


def test_guard_explicit_metavar_and_nargs(runner):
    @click.command()
    @click.option("--size", type=click.Tuple([int, int]), metavar="DIMS")
    @click.option("--pair", type=int, nargs=2)
    def opt_cli(size, pair):
        pass

    r = runner.invoke(opt_cli, ["--help"], terminal_width=120)
    lines = r.output.splitlines()
    assert "  --size DIMS" in lines
    assert "  --pair INTEGER..." in lines

    @click.command()
    @click.argument("size", type=click.Tuple([int, int]), metavar="DIMS")
    def cli(size):
        pass

    r = runner.invoke(cli, ["--help"], terminal_width=120)
    assert "Usage: cli [OPTIONS] DIMS" in r.output.splitlines()
    r = runner.invoke(cli, ["3", "x"], terminal_width=120)
    assert r.exit_code == 2
    assert "Error: Invalid value for 'DIMS': 'x' is not a valid integer." in r.output


def test_guard_missing_parameter_tuple_option(runner):
    @click.command()
    @click.option("--size", type=click.Tuple([int, int]), required=True)
    def cli(size):
        pass

    r = runner.invoke(cli, [])
    assert r.exit_code == 2
    assert r.output == (
        "Usage: cli [OPTIONS]\nTry 'cli --help' for help.\n\n"
        "Error: Missing option '--size'.\n"
    )
    opt = click.Option(["--size"], type=click.Tuple([int, int]), required=True)
    assert click.MissingParameter(param=opt).format_message() == "Missing option '--size'."
