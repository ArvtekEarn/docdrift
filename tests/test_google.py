from helpers import codes, d, fix


def test_add_missing_param_with_type_and_keep_text():
    out, reps = fix('''
    def f(a: int, b: list[str]):
        """Sum.

        Args:
            a (int): the first one,
                on two lines.
        """
    ''')
    assert out == d('''
    def f(a: int, b: list[str]):
        """Sum.

        Args:
            a (int): the first one,
                on two lines.
            b (list[str]): TODO
        """
    ''')
    assert [f.code for f in reps[0].findings] == ["DD101"]


def test_remove_deleted_param():
    out, _ = fix('''
    def f(a):
        """Sum.

        Args:
            a: kept.
            old (int): gone
                with continuation.
        """
    ''')
    assert "old" not in out and "a: kept." in out


def test_reorder_to_signature():
    out, reps = fix('''
    def f(a, b, c):
        """Sum.

        Args:
            c: see.
            a: ay.
            b: bee.
        """
    ''')
    assert out.index("a: ay.") < out.index("b: bee.") < out.index("c: see.")
    assert [f.code for f in reps[0].findings] == ["DD103"]


def test_missing_entry_goes_after_previous_param_without_reordering_others():
    out, _ = fix('''
    def f(a, b, c):
        """Sum.

        Args:
            a: ay.
            c: see.
        """
    ''')
    assert out.index("a: ay.") < out.index("b: TODO") < out.index("c: see.")


def test_create_args_section_before_returns():
    out, _ = fix('''
    def f(a: int) -> int:
        """Sum.

        Returns:
            int: total.
        """
        return a
    ''')
    assert out == d('''
    def f(a: int) -> int:
        """Sum.

        Args:
            a (int): TODO

        Returns:
            int: total.
        """
        return a
    ''')


def test_add_returns_and_raises():
    out, reps = fix('''
    def f(a):
        """Sum.

        Args:
            a: ay.
        """
        if not a:
            raise ValueError("no")
        return a + 1
    ''')
    assert out == d('''
    def f(a):
        """Sum.

        Args:
            a: ay.

        Returns:
            TODO

        Raises:
            ValueError: TODO
        """
        if not a:
            raise ValueError("no")
        return a + 1
    ''')
    assert sorted(f.code for f in reps[0].findings) == ["DD201", "DD301"]


def test_remove_returns_when_annotated_none():
    out, _ = fix('''
    def f(a) -> None:
        """Sum.

        Args:
            a: ay.

        Returns:
            int: was a value once.
        """
    ''')
    assert out == d('''
    def f(a) -> None:
        """Sum.

        Args:
            a: ay.
        """
    ''')


def test_raises_appended_to_existing_section():
    out, _ = fix('''
    def f():
        """Sum.

        Raises:
            KeyError: when.
        """
        raise errors.Boom()
    ''')
    assert "KeyError: when.\n        errors.Boom: TODO" in out


def test_documented_raises_kept_and_matched_by_last_name():
    assert codes('''
    def f():
        """Sum.

        Raises:
            Boom: from a callee.
        """
        raise errors.Boom()
    ''') == []


def test_variable_raise_and_not_implemented_ignored():
    assert codes('''
    def f(a):
        """Sum.

        Args:
            a: ay.
        """
        try:
            pass
        except Exception as err:
            raise err
        raise NotImplementedError
    ''') == []


def test_closing_quotes_on_text_line():
    out, _ = fix('''
    def f(a, b):
        """Sum.

        Args:
            a: ay."""
    ''')
    assert out == d('''
    def f(a, b):
        """Sum.

        Args:
            a: ay.
            b: TODO
        """
    ''')


def test_closing_quotes_on_text_line_kept_when_end_untouched():
    out, _ = fix('''
    def f(a, b):
        """Sum.

        Args:
            b: bee.
            a: ay.

        Note:
            text."""
    ''')
    assert out.endswith('text."""\n')
    assert out.index("a: ay.") < out.index("b: bee.")


def test_blank_separated_entries_keep_spacing():
    out, _ = fix('''
    def f(a, b):
        """Sum.

        Args:
            b: bee.

            a: ay.
        """
    ''')
    assert "a: ay.\n\n        b: bee.\n" in out


def test_free_text_in_args_only_appends():
    out, _ = fix('''
    def f(a, b):
        """Sum.

        Args:
            This takes things.
            a: ay.
        """
    ''')
    assert "This takes things." in out and "b: TODO" in out


def test_all_params_removed_drops_section():
    out, _ = fix('''
    def f() -> int:
        """Sum.

        Args:
            a: gone.

        Returns:
            int: one.
        """
        return 1
    ''')
    assert "Args" not in out
    assert '"""Sum.\n\n    Returns:' in out


def test_single_quotes_and_raw_prefix():
    out, _ = fix("""
    def f(a, b):
        r'''Sum \\d.

        Args:
            a: ay.
        '''
    """)
    assert "b: TODO" in out and "r'''Sum" in out


def test_ignore_codes():
    src = '''
    def f(a):
        """Sum.

        Args:
            a: ay.
        """
        raise ValueError
    '''
    assert codes(src) == ["DD301"]
    assert codes(src, codes={"DD101", "DD102", "DD103", "DD201", "DD202"}) == []


def test_kwargs_keys_documented_as_args_are_not_removed():
    out, reps = fix('''
    def request(method, url, **kwargs):
        """Send.

        Args:
            method: verb.
            url: where.
            timeout (float): passed through kwargs.
        """
    ''')
    assert "timeout (float): passed through kwargs." in out
    assert [f.code for f in reps[0].findings] == ["DD101"]  # only **kwargs itself


def test_nested_parentheses_in_type():
    assert codes('''
    def f(children, region):
        """F.

        Args:
            children (Sequence(Layout)): kids.
            region (Region): where.
        """
    ''') == []


def test_entry_with_forgotten_colon_counts_as_documented():
    out, reps = fix('''
    def f(text, cell_position):
        """F.

        Args:
            text: Text.
            cell_position Offset in cells.
        """
    ''')
    assert reps == [] and out.count("cell_position") == 2


def test_rename_keeps_description():
    out, reps = fix('''
    def cell_len(text: str, version: str = "auto") -> int:
        """Cell length.

        Args:
            text: String to measure.
            unicode_version (str): Unicode version, "auto" to detect.

        Returns:
            Length.
        """
        return 1
    ''')
    assert '        version (str): Unicode version, "auto" to detect.' in out
    assert "TODO" not in out
    assert sorted(f.code for f in reps[0].findings) == ["DD101", "DD102"]
    assert "renamed to 'version'" in reps[0].findings[1].message


def test_two_new_one_stale_is_not_a_rename():
    out, _ = fix('''
    def f(a, b, c):
        """F.

        Args:
            a: ay.
            old: stale.
        """
    ''')
    assert "old" not in out and "b: TODO" in out and "c: TODO" in out


def test_rename_takes_new_annotation_and_keeps_optional():
    out, _ = fix('''
    def f(a, size: int = 3):
        """F.

        Args:
            a: ay.
            length (float, optional): How long.
        """
    ''')
    assert "size (int, optional): How long." in out


def test_lookalike_rename_among_several_new_params():
    out, _ = fix('''
    def get_row(self, widths, level="row", edge=True):
        """Row.

        Args:
            width (list[int]): Widths of columns.
        """
    ''')
    assert "widths (list[int]): Widths of columns." in out
    assert "level: TODO" in out and "edge: TODO" in out
