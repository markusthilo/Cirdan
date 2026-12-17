#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from re import compile as re_compile, Pattern, error as ReError

class RegEx:
	"""Search a string against one or more regular expressions.

	``search`` returns the first matching pattern string (for messages / wishlist
	bookkeeping), or ``None``. Empty pattern strings are rejected: ``re`` treats
	``""`` as a match at every position.
	"""

	def __init__(self, patterns: list[str] | tuple[str, ...] | str) -> None:
		if isinstance(patterns, str):
			patterns = (patterns,)
		compiled: list[Pattern[str]] = []
		for pattern in patterns:
			if not isinstance(pattern, str):
				raise ValueError(f"Regular expression must be a string: {pattern!r}")
			if not pattern:
				raise ValueError("Regular expression must not be empty")
			try:
				compiled.append(re_compile(pattern))
			except ReError as exc:
				raise ValueError(f"Invalid regular expression: {pattern!r}") from exc
		self._compiled = tuple(compiled)

	def __bool__(self) -> bool:
		"""False when there are no patterns"""
		return bool(self._compiled)

	def get_patterns(self) -> tuple[str, ...]:
		"""Return the original pattern strings"""
		return tuple(regex.pattern for regex in self._compiled)

	def search(self, arg_str: str) -> str | None:
		"""Return first matching pattern string, or None"""
		for regex in self._compiled:
			if regex.search(arg_str):
				return regex.pattern
		return None

	def __repr__(self) -> str:
		return f"RegEx({list(self.get_patterns())!r})"
