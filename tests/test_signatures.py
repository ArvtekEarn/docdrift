from helpers import codes, d, fix


def test_methods_skip_self_and_cls_but_not_staticmethod_args():
    assert codes('''
    class A:
        def m(self, x):
            """M.

            Args:
                x: ex.
            """

        @classmethod
        def c(cls, y):
            """C.

            Args:
                y: why.
            """

        @staticmethod
        def s(z):
            """S.

            Args:
                z: zed.
            """
    ''') == []


def test_multiline_signature_and_decorators_and_async():
    out, reps = fix('''
    import functools

    @functools.lru_cache(maxsize=None)
    @other
    async def fetch(
        url: str,
        *,
        timeout: float = 1.0,
        retries: int = 3,
    ) -> bytes:
        """Fetch.

        Args:
            url (str): where.
            timeout (float): how long.
        """
        return await get(url)
    ''')
    assert "retries (int): TODO" in out and "bytes: TODO" in out
    assert reps[0].qualname == "fetch"


def test_star_args_names_with_and_without_stars_match():
    assert codes('''
    def f(*args, **kwargs):
        """F.

        Args:
            args: positional.
            **kwargs: keywords.
        """
    ''') == []


def test_positional_only_and_kw_only():
    out, _ = fix('''
    def f(a, /, b, *, c):
        """F.

        Args:
            a: ay.
        """
    ''')
    assert "b: TODO\n        c: TODO" in out


def test_short_docstrings_and_missing_docstrings_are_skipped():
    assert codes('''
    def f(a, b):
        """Only a summary."""

    def g(a):
        """Summary.

        Longer prose, no sections.
        """

    def h(a):
        return a
    ''') == []


def test_generators_properties_init_and_overload_skip_returns():
    assert codes('''
    import typing

    class A:
        def __init__(self, a):
            """Init.

            Args:
                a: ay.
            """
            self.a = a

        @property
        def p(self) -> int:
            """P.

            Raises:
                KeyError: never.
            """
            return 1

    def gen(a):
        """Gen.

        Args:
            a: ay.
        """
        yield a

    @typing.overload
    def o(a: int) -> int:
        """O.

        Args:
            b: wrong but overload.
        """
    ''') == []


def test_nested_functions_have_their_own_reports():
    out, reps = fix('''
    def outer(a):
        """Outer.

        Args:
            a: ay.
        """
        def inner(b):
            """Inner.

            Args:
                c: wrong.
            """
            return b
        return inner
    ''')
    names = [r.qualname for r in reps]
    assert names == ["outer", "outer.inner"]  # outer returns a value, inner both
    assert "            b: wrong." in out  # c -> b looks like a rename: text kept


def test_return_none_explicit_does_not_need_returns():
    assert codes('''
    def f(a):
        """F.

        Args:
            a: ay.
        """
        if a:
            return None
        return
    ''') == []


def test_crlf_line_endings_preserved():
    src = 'def f(a, b):\r\n    """F.\r\n\r\n    Args:\r\n        a: ay.\r\n    """\r\n'
    from docdrift.analyze import analyze_source, fix_source
    out = fix_source(src, analyze_source(src, "m.py"))
    assert out == 'def f(a, b):\r\n    """F.\r\n\r\n    Args:\r\n        a: ay.\r\n        b: TODO\r\n    """\r\n'


def test_raise_and_return_in_nested_function_do_not_count_for_outer():
    assert codes('''
    def outer(a):
        """Outer.

        Args:
            a: ay.
        """
        def helper(x):
            if x:
                raise KeyError(x)
            return x
        helper(a)
    ''') == []


def test_abstract_stub_does_not_need_returns():
    assert codes('''
    class Base:
        def divide(self, region) -> "Iterable[int]":
            """Divide.

            Args:
                region: where.
            """

        def other(self, x) -> int:
            """Other.

            Args:
                x: ex.
            """
            raise NotImplementedError
    ''') == []
