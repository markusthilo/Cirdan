#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from typing import TYPE_CHECKING
from tkinter import Toplevel, StringVar, TclError
from tkinter.ttk import Frame, Label, Treeview, Scrollbar, Button, OptionMenu
from tkinter.messagebox import showerror
from idlelib.tooltip import Hovertip
from classes.path import Path
from classes.destination import Destination
if TYPE_CHECKING:
	from classes.gui import Gui

class ToDoDialog(Toplevel):
	"""Dialog to pick a halted destination subdir and a further-processing option."""

	def __init__(self, gui: Gui) -> None:
		# Do not name this `_root` — that shadows tkinter.Misc._root()
		self._gui = gui
		self._labels = self._gui.labels
		self._destination = Destination(self._gui.settings)
		self._sub_dir_paths = self._destination.check_sub_dirs()
		if not self._sub_dir_paths:
			raise ValueError(self._labels.no_sub_dirs_todo)
		todos_map = self._gui.settings.destination_todos
		if not todos_map:
			raise ValueError(self._labels.select_destination_first)
		# Config uses check_box: true for real tasks, false for "Do nothing"
		self._todos = tuple(
			todo for todo, values in todos_map.items() if values.get("check_box")
		)
		if not self._todos:
			raise ValueError(self._labels.todo_dialog_select)

		super().__init__(self._gui)
		self.title(self._labels.create_todo)
		self.transient(self._gui)
		self.grab_set()
		self.protocol("WM_DELETE_WINDOW", self.destroy)
		self.minsize(self._gui.min_size_x, self._gui.min_size_y)
		self.geometry(f"{self._gui.min_size_x}x{self._gui.min_size_y}")
		self.resizable(True, True)
		pad = self._gui._pad
		### Header ###
		frame = Frame(self)
		frame.pack(fill="x", padx=pad, pady=pad)
		Label(frame, text=self._labels.select_todo_dir).pack(side="left", padx=pad)
		### Tree ###
		frame = Frame(self)
		frame.pack(fill="both", expand=True, padx=pad, pady=(0, pad))
		self._tree = Treeview(frame, show="tree", selectmode="browse")
		for sub_dir_path in self._destination.sub_dir_paths:
			parent_iid = f"{sub_dir_path}"
			self._tree.insert("", "end", text=sub_dir_path.name, iid=parent_iid)
			try:
				entries = list(sub_dir_path.iterdir())
			except OSError:
				continue
			for path in entries:
				try:
					if path.is_dir():
						self._tree.insert(parent_iid, "end", text=f"\U0001F5C2 {path.name}", iid=f"{path}")
				except OSError:
					continue
			for path in entries:
				try:
					if path.is_file():
						self._tree.insert(parent_iid, "end", text=f"\U0001F5C5 {path.name}", iid=f"{path}")
				except OSError:
					continue
		if len(self._destination.sub_dir_paths) == 1:
			only = f"{self._destination.sub_dir_paths[0]}"
			self._tree.selection_set(only)
			self._tree.focus(only)
		self._tree.pack(side="left", fill="both", expand=True)
		vsb = Scrollbar(frame, orient="vertical", command=self._tree.yview)
		vsb.pack(side="right", fill="y")
		self._tree.configure(yscrollcommand=vsb.set)
		### Todo ###
		frame = Frame(self)
		frame.pack(fill="x", pady=(0, pad))
		self._todo = StringVar()
		if len(self._todos) > 1:
			element = OptionMenu(frame, self._todo)
			element.set_menu(self._labels.todo_dialog_select, *self._todos)
			element.configure(
				width=max(len(self._labels.todo_dialog_select), *(len(todo) for todo in self._todos))
			)
		else:
			element = Label(frame, text=self._todos[0])
			self._todo.set(self._todos[0])
		element.pack(side="left", padx=pad)
		tip = getattr(self._labels, "todo_dialog_tip", None) or self._labels.todo_tip
		Hovertip(element, tip)
		Button(frame, text=self._labels.cancel, command=self.destroy).pack(side="right", padx=pad)
		Button(frame, text=self._labels.launch, command=self._create).pack(side="right", padx=pad)

	def _prepare_dialog(self) -> None:
		"""Map the main window so the next message box stays in front of it"""
		self._gui.prepare_dialog()

	def _selected_sub_dir(self) -> Path | None:
		"""Resolve tree selection to a top-level destination sub directory"""
		selection = self._tree.selection()
		if not selection:
			return None
		selected_path = Path(selection[0])
		if selected_path in self._destination.sub_dir_paths:
			return selected_path
		parent_iid = self._tree.parent(selection[0])
		if not parent_iid:
			return None
		parent_path = Path(parent_iid)
		if parent_path in self._destination.sub_dir_paths:
			return parent_path
		return None

	def _create(self) -> None:
		"""Validate selection and ask the GUI to write trigger/todo files"""
		selected_path = self._selected_sub_dir()
		if selected_path is None:
			self._prepare_dialog()
			showerror(parent=self, title=self._labels.error, message=self._labels.select_todo_dir)
			return
		todo = self._todo.get()
		if todo not in self._todos:
			self._prepare_dialog()
			showerror(parent=self, title=self._labels.error, message=self._labels.todo_dialog_select)
			return
		self._gui.create_todo(selected_path, self._destination, todo)
