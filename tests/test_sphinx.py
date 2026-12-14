from helpers import d, fix


def test_sphinx_add_remove_reorder_with_types():
    out, reps = fix('''
    def f(a: int, b: str, c, d=None):
        """Sum.

        :param c: see.
        :param old: gone.
        :type old: int
        :param a: ay.
        :type a: int
        :returns: total.
        :rtype: int
        """
        return 1
    ''')
    assert out == d('''
    def f(a: int, b: str, c, d=None):
        """Sum.

        :param a: ay.
        :type a: int
        :param b: TODO
        :type b: str
        :param c: see.
        :param d: TODO
        :returns: total.
        :rtype: int
        """
        return 1
    ''')
    assert sorted(f.code for f in reps[0].findings) == ["DD101", "DD101", "DD102", "DD103"]


def test_sphinx_add_returns_raises_and_star_args():
    out, _ = fix('''
    def f(*args, **kwargs) -> bool:
        """Sum.

        :param args: things.
        """
        if not args:
            raise ValueError("x")
        return True
    ''')
    assert out == d('''
    def f(*args, **kwargs) -> bool:
        """Sum.

        :param args: things.
        :param **kwargs: TODO
        :returns: TODO
        :rtype: bool
        :raises ValueError: TODO
        """
        if not args:
            raise ValueError("x")
        return True
    ''')


def test_sphinx_multiline_field_and_typed_param():
    out, reps = fix('''
    def f(a, b):
        """Sum.

        :param int a: ay,
            continued.
        :raises KeyError: when.
        """
        raise KeyError
    ''')
    assert out == d('''
    def f(a, b):
        """Sum.

        :param int a: ay,
            continued.
        :param b: TODO
        :raises KeyError: when.
        """
        raise KeyError
    ''')


def test_sphinx_remove_returns_for_none():
    out, _ = fix('''
    def f(a) -> None:
        """Sum.

        :param a: ay.
        :returns: nothing really.
        :rtype: int
        """
    ''')
    assert ":returns" not in out and ":rtype" not in out and ":param a: ay." in out


def test_sphinx_rename_renames_param_and_type():
    out, _ = fix('''
    def f(a, size):
        """F.

        :param a: ay.
        :param int length: how long.
        :type length: int
        """
    ''')
    assert ":param int size: how long." in out and ":type size: int" in out


def test_sphinx_rename_updates_inline_and_type_field_from_annotation():
    out, _ = fix('''
    def f(a, size: float):
        """F.

        :param a: ay.
        :param int length: how long.
        :type length: int
        """
    ''')
    assert ":param float size: how long." in out and ":type size: float" in out
