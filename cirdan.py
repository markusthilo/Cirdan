#!/usr/bin/env python3
# -*- coding: utf-8 -*-

__author__ = "Markus Thilo"
__license__ = "MIT"
__email__ = "markus.thilo@proton.me"
__description__ = "Copy to Import/Remote Directory Across Network - a custom upload/copy tool"

from sys import exit
from traceback import format_exc
from argparse import ArgumentParser
from classes.path import Path
from classes.settings import Settings
from classes.logger import Logger
from classes.source import Source
from classes.worker import Worker
from classes.gui import Gui

if __name__ == "__main__":  # start here when run as application
	### private functions for error handling ###
	def _check_for_error(rel_path, error):
		"""Handle insertion error"""
		if isinstance(error, Exception):
			raise ValueError(error) from None
		elif isinstance(error, int):
			raise ValueError(
				settings.labels.path_too_long.replace(
					"#1", str(rel_path)).replace(
					"#2", str(error)).replace(
					"#3", str(settings.max_path_length)
				)
			) from None
		elif isinstance(error, str):
			raise ValueError(
				settings.labels.blacklisted.replace(
					"#1", str(rel_path)).replace(
					"#2", error
				)
			) from None
	### end of private functions for error handling ###
	argparser = ArgumentParser(
		description = __description__,
		epilog = f"Version: {Settings.get_version()}, Author: {__author__}, Email: {__email__}, License: {__license__}"
	)
	argparser.add_argument("-c", "--config", type=Path, metavar="FILE",
		help="Use the given config file instead of config.json in the application directory")
	argparser.add_argument("-d", "--destination", type=str, metavar="STRING",
		help="Destination to copy to")
	argparser.add_argument("-g", "--gui", action="store_true",
		help="Force GUI mode (default when no source directory is given)")
	argparser.add_argument("-l", "--log", type=Path, metavar="FILE",
		help="File to store log")
	argparser.add_argument("-m", "--mail", type=str, metavar="STRING",
		help="Send e-mail when copy process has finished, argument is mail address without domain (e.g. john.doe for john.doe@example.net)")
	argparser.add_argument("-n", "--nocheck", action="store_true",
		help="Disable checking source tree (whitelist, blacklist, path length)")
	argparser.add_argument("-o", "--top", type=str, metavar="STRING",
		help="Top level directory name")
	argparser.add_argument("-p", "--path", type=Path, metavar="DIRECTORY",
		help='Path of parent directory to copy to (overwrites "destinations"/"path" in config file, needs -d/--destination)')
	argparser.add_argument("-s", "--subject", type=str, metavar="STRING",
		help="Use the given subject for the e-mail")
	argparser.add_argument("-t", "--todo", type=str, metavar="STRING",
		help="Write metadata file, parameter will select the metadata content (needs -d/--destination)")
	argparser.add_argument("-u", "--username", type=str, metavar="STRING",
		help="Use the given username instead of logon")
	argparser.add_argument("-v", "--version", action="store_true",
		help="Print version number")
	argparser.add_argument("-w", "--wishlist", action="store_true",
		help="Check wishlist (necessary files below top level directory)")
	argparser.add_argument("sources", nargs="*", help="Source directories or files", type=Path, metavar="DIRECTORY|FILE")
	args = argparser.parse_args()
	if args.version:
		print(Settings.get_version())
		exit(0)
	use_gui = args.gui or not args.sources
	if args.path and not args.destination:
		msg = "Destination (-d/--destination) is required when using -p/--path"
		if use_gui:
			Gui.startup_error(msg)
		raise RuntimeError(msg) from None
	if args.todo and not args.destination:
		msg = "Destination (-d/--destination) is required when using -t/--todo"
		if use_gui:
			Gui.startup_error(msg)
		raise RuntimeError(msg) from None
	try:	# handle startup error before logging
		settings = Settings(
			config = args.config,
			source_name = args.top,
			destination_name = args.destination,
			destination_path = args.path,
			todo = args.todo,
			no_source_check = args.nocheck,
			username = args.username,
			mail_to = args.mail,
			mail_subject = args.subject,
			user_log = args.log,
		)
		logger = Logger(settings)
	except Exception:	# error before logging
		msg = format_exc()
		if use_gui:
			Gui.startup_error(msg)
		raise RuntimeError(msg) from None
	if use_gui:
		Gui(settings, logger, args.sources).mainloop()	# launch gui window
	else:
		try:
			if not settings.destination_path:
				raise ValueError(settings.labels.no_accessible_destination) from None
			if args.todo and settings.selected_todo != args.todo:
				raise ValueError(settings.labels.missing_todo_msg) from None
			source = Source(settings)
			for arg in args.sources:
				if arg.is_dir():
					if source.top_dir(arg):
						if source.top_dir_path:
							raise ValueError(settings.labels.top_dir_already_set) from None
						for rel_path, error in source.insert_top_dir(arg):
							_check_for_error(rel_path, error)
							print(f"{settings.labels.inserted} {rel_path}")
					elif source.sub_dir(arg):
						if dir_name := source.sub_dir_already_set(arg):
							raise ValueError(settings.labels.sub_dir_already_set.replace("#", dir_name)) from None
						for rel_path, error in source.add_sub_dir(arg):
							_check_for_error(rel_path, error)
							print(f"{settings.labels.inserted} {rel_path}")
					else:
						raise ValueError(settings.labels.not_a_valid_argument.replace("#", str(arg))) from None
				elif arg.is_file():
					print(f"{settings.labels.inserted} {source.add_sub_file(arg)}")
				else:
					raise ValueError(settings.labels.not_a_valid_argument.replace("#", str(arg))) from None
			if args.wishlist:
				matches, missing = source.get_wishes()
				if matches:
					print(settings.labels.found_wishes.replace("#", "\n".join(matches)))
				if missing:
					raise FileNotFoundError(settings.labels.missing_wishes.replace("#", "\n".join(missing))) from None
			if not source.name:
				joined = " ".join(str(path) for path in args.sources)
				raise ValueError(settings.labels.error_inserting_source.replace("#", joined)) from None
			if err := logger.add_remote(source):
				raise RuntimeError(err) from None
			if settings.user_log:
				logger.add_user(settings.user_log)
			returncode = Worker(source, settings).run()
			logger.close_user()
			logger.close_remote()
			exit(2 if returncode == "killed" else int(returncode))
		except Exception:
			raise RuntimeError(logger.crash()) from None
