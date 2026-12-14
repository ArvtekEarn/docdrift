from helpers import d, fix


def test_numpy_add_remove_reorder():
    out, reps = fix('''
    def f(a: int, b, c: float = 1.0, d=None):
        """Sum.

        Parameters
        ----------
        c : float
            see.
        gone : str
            removed.
        a : int
            ay.
        """
    ''')
    assert out == d('''
    def f(a: int, b, c: float = 1.0, d=None):
        """Sum.

        Parameters
        ----------
        a : int
            ay.
        b
            TODO
        c : float
            see.
        d
            TODO
        """
    ''')
    assert sorted(f.code for f in reps[0].findings) == ["DD101", "DD101", "DD102", "DD103"]


def test_numpy_create_parameters_and_returns_before_raises():
    out, _ = fix('''
    def f(x: int) -> "np.ndarray":
        """Do.

        Raises
        ------
        KeyError
            when.

        Notes
        -----
        Some notes.
        """
        if x:
            raise TypeError("x")
        return x
    ''')
    assert out == d('''
    def f(x: int) -> "np.ndarray":
        """Do.

        Parameters
        ----------
        x : int
            TODO

        Returns
        -------
        np.ndarray
            TODO

        Raises
        ------
        KeyError
            when.
        TypeError
            TODO

        Notes
        -----
        Some notes.
        """
        if x:
            raise TypeError("x")
        return x
    ''')


def test_numpy_only_notes_is_short_and_skipped():
    _, reps = fix('''
    def f(x):
        """Do.

        Notes
        -----
        Some notes.
        """
    ''')
    assert reps == []


def test_numpy_combined_names_count_as_documented():
    out, reps = fix('''
    def f(x, y):
        """Do.

        Parameters
        ----------
        x, y : int
            coords.
        """
    ''')
    assert reps == []


def test_numpy_returns_removed():
    out, _ = fix('''
    def f(x) -> None:
        """Do.

        Parameters
        ----------
        x : int
            ex.

        Returns
        -------
        int
            no more.
        """
    ''')
    assert "Returns" not in out and out.rstrip().endswith('ex.\n    """')


def test_numpy_unknown_underlined_titles_end_sections():
    _, reps = fix('''
    def f(x):
        """Do.

        Parameters
        ----------
        x : int
            ex.

        Warning
        -------
        Careful.
        """
    ''')
    assert reps == []


def test_numpy_name_list_wrapped_over_two_lines():
    _, reps = fix('''
    def f(a, b, c, d, e):
        """Do.

        Parameters
        ----------
        a, b, c,
        d: float
            One value.
        e : int
            ee.
        """
    ''')
    assert reps == []


def test_numpy_rename_keeps_description():
    out, _ = fix('''
    def f(x, gamma):
        """Do.

        Parameters
        ----------
        x : int
            ex.
        alpha : float
            Smoothing factor.
        """
    ''')
    assert "    gamma : float\n        Smoothing factor." in out


def test_numpy_rename_takes_annotation():
    out, _ = fix('''
    def f(x, gamma: float = 0.5):
        """Do.

        Parameters
        ----------
        x : int
            ex.
        alpha : int, optional
            Smoothing factor.
        """
    ''')
    assert "    gamma : float, optional\n        Smoothing factor." in out
