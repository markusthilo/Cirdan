/* Move the contents of a source directory into a target directory.
 * Entries stay at the same level: srcdir\file becomes targetdir\file.
 * Source and target are on the same volume; moves use MoveFileExW rename.
 * Directories are merged recursively. Existing target files are overwritten
 * without asking. The exit code is the number of overwritten files.
 * On the first failure, the process aborts and reports to stderr.
 * If the target directory does not exist, it is created. Stdout stays empty.
 *
 * cl /O2 /utf-8 c/moveto_win.c
 * x86_64-w64-mingw32-gcc -O2 -o moveto.exe c/moveto_win.c -lshell32
 */

#define VERSION "1.0.0-2026-12-15"

#define WIN32_LEAN_AND_MEAN
#define _WIN32_WINNT 0x0601
#include <windows.h>
#include <shellapi.h>
#include <stdio.h>
#include <string.h>
#include <io.h>
#include <fcntl.h>

#ifdef _MSC_VER
#pragma comment(lib, "shell32.lib")
#endif

static int g_overwrites;

static int ends_with_sep(LPCWSTR path, int len)
{
	return len > 0 && (path[len - 1] == L'\\' || path[len - 1] == L'/');
}

static int is_same_or_child(LPCWSTR parent, LPCWSTR child)
{
	int plen = lstrlenW(parent);
	int clen = lstrlenW(child);
	int parent_root;

	if (plen > 1 && ends_with_sep(parent, plen) && !(plen == 3 && parent[1] == L':'))
		plen--;
	parent_root = ends_with_sep(parent, plen);
	if (clen < plen)
		return 0;
	if (CompareStringOrdinal(parent, plen, child, plen, TRUE) != CSTR_EQUAL)
		return 0;
	if (clen == plen || parent_root)
		return 1;
	return child[plen] == L'\\' || child[plen] == L'/';
}

static void fail(LPCWSTR what)
{
	fwprintf(stderr, L"%s failed: %lu\n", what, GetLastError());
}

static void fail_path(LPCWSTR path, LPCWSTR what)
{
	fwprintf(stderr, L"%s: %s failed: %lu\n", path, what, GetLastError());
}

static LPWSTR join_dir_file(LPCWSTR dir, LPCWSTR name)
{
	int dlen = lstrlenW(dir);
	int nlen = lstrlenW(name);
	int sep = (dlen == 0 || (dir[dlen - 1] != L'\\' && dir[dlen - 1] != L'/'));
	LPWSTR out = (LPWSTR)LocalAlloc(LMEM_FIXED,
		(dlen + sep + nlen + 1) * sizeof(WCHAR));

	if (!out)
		return NULL;
	lstrcpyW(out, dir);
	if (sep)
		lstrcatW(out, L"\\");
	lstrcatW(out, name);
	return out;
}

static LPWSTR wcsdup_w(LPCWSTR s)
{
	int n = lstrlenW(s);
	LPWSTR out = (LPWSTR)LocalAlloc(LMEM_FIXED, (n + 1) * sizeof(WCHAR));

	if (out)
		lstrcpyW(out, s);
	return out;
}

static void strip_dir_slash(LPWSTR path)
{
	int n = lstrlenW(path);

	while (n > 1 && ends_with_sep(path, n) && path[n - 2] != L':')
		path[--n] = 0;
}

static void slashes_to_backslashes(LPWSTR path)
{
	for (; *path; path++) {
		if (*path == L'/')
			*path = L'\\';
	}
}

static LPWSTR full_path(LPCWSTR path)
{
	DWORD n;
	LPWSTR tmp, out;
	int len = lstrlenW(path);

	tmp = (LPWSTR)LocalAlloc(LMEM_FIXED, (len + 1) * sizeof(WCHAR));
	if (!tmp)
		return NULL;
	lstrcpyW(tmp, path);
	slashes_to_backslashes(tmp);
	n = GetFullPathNameW(tmp, 0, NULL, NULL);
	if (!n) {
		LocalFree(tmp);
		return NULL;
	}
	out = (LPWSTR)LocalAlloc(LMEM_FIXED, n * sizeof(WCHAR));
	if (!out) {
		LocalFree(tmp);
		return NULL;
	}
	if (!GetFullPathNameW(tmp, n, out, NULL)) {
		LocalFree(tmp);
		LocalFree(out);
		return NULL;
	}
	LocalFree(tmp);
	strip_dir_slash(out);
	return out;
}

static int mkdir_p(LPCWSTR path)
{
	LPWSTR tmp;
	int i, n, start = 1;

	if (CreateDirectoryW(path, NULL) || GetLastError() == ERROR_ALREADY_EXISTS)
		return 0;
	if (GetLastError() != ERROR_PATH_NOT_FOUND)
		return -1;
	tmp = wcsdup_w(path);
	if (!tmp)
		return -1;
	n = lstrlenW(tmp);
	if (n >= 2 && tmp[0] == L'\\' && tmp[1] == L'\\') {
		/* UNC \\server\share\... — skip server and share */
		int seps = 0;

		start = n;
		for (i = 2; i < n; i++) {
			if (tmp[i] == L'\\' || tmp[i] == L'/') {
				seps++;
				if (seps == 2) {
					start = i + 1;
					break;
				}
			}
		}
	} else if (n >= 3 && tmp[1] == L':') {
		start = 3; /* X:\... */
	}
	for (i = start; i < n; i++) {
		if (tmp[i] != L'\\' && tmp[i] != L'/')
			continue;
		tmp[i] = 0;
		if (!CreateDirectoryW(tmp, NULL) && GetLastError() != ERROR_ALREADY_EXISTS) {
			LocalFree(tmp);
			return -1;
		}
		tmp[i] = L'\\';
	}
	if (!CreateDirectoryW(tmp, NULL) && GetLastError() != ERROR_ALREADY_EXISTS) {
		LocalFree(tmp);
		return -1;
	}
	LocalFree(tmp);
	return 0;
}

static int move_file(LPCWSTR src, LPCWSTR dst)
{
	DWORD attr = GetFileAttributesW(dst);
	int existed = 0;

	if (attr != INVALID_FILE_ATTRIBUTES) {
		if (attr & FILE_ATTRIBUTE_DIRECTORY) {
			SetLastError(ERROR_DIRECTORY);
			return -1;
		}
		if (attr & FILE_ATTRIBUTE_READONLY)
			SetFileAttributesW(dst, attr & ~FILE_ATTRIBUTE_READONLY);
		existed = 1;
	} else if (GetLastError() != ERROR_FILE_NOT_FOUND && GetLastError() != ERROR_PATH_NOT_FOUND) {
		return -1;
	}
	if (MoveFileExW(src, dst, MOVEFILE_REPLACE_EXISTING)) {
		if (existed)
			g_overwrites++;
		return 0;
	}
	return -1;
}

static int move_tree(LPCWSTR src, LPCWSTR dst);

static int move_entry(LPCWSTR src, LPCWSTR dst, DWORD src_attr)
{
	DWORD dst_attr;

	if ((src_attr & FILE_ATTRIBUTE_DIRECTORY) && !(src_attr & FILE_ATTRIBUTE_REPARSE_POINT)) {
		dst_attr = GetFileAttributesW(dst);
		if (dst_attr != INVALID_FILE_ATTRIBUTES) {
			if (!(dst_attr & FILE_ATTRIBUTE_DIRECTORY) || (dst_attr & FILE_ATTRIBUTE_REPARSE_POINT)) {
				SetLastError(ERROR_DIRECTORY);
				return -1;
			}
			if (move_tree(src, dst) != 0)
				return -1;
			if (!RemoveDirectoryW(src))
				return -1;
			return 0;
		}
		{
			DWORD e = GetLastError();

			if (e != ERROR_FILE_NOT_FOUND && e != ERROR_PATH_NOT_FOUND)
				return -1;
		}
		if (MoveFileExW(src, dst, 0))
			return 0;
		return -1;
	}
	return move_file(src, dst);
}

static int move_tree(LPCWSTR src, LPCWSTR dst)
{
	WIN32_FIND_DATAW fd;
	HANDLE find = INVALID_HANDLE_VALUE;
	LPWSTR pattern = NULL;
	int rc = -1;
	DWORD err;

	pattern = join_dir_file(src, L"*");
	if (!pattern) {
		fail(L"Build search path");
		return -1;
	}
	find = FindFirstFileExW(pattern, FindExInfoBasic, &fd,
		FindExSearchNameMatch, NULL, FIND_FIRST_EX_LARGE_FETCH);
	if (find == INVALID_HANDLE_VALUE) {
		err = GetLastError();
		LocalFree(pattern);
		if (err == ERROR_FILE_NOT_FOUND)
			return 0;
		SetLastError(err);
		fail_path(src, L"List directory");
		return -1;
	}
	rc = 0;
	do {
		LPWSTR child_src;
		LPWSTR child_dst;

		if (fd.cFileName[0] == L'.' && (fd.cFileName[1] == 0
			|| (fd.cFileName[1] == L'.' && fd.cFileName[2] == 0)))
			continue;
		child_src = join_dir_file(src, fd.cFileName);
		child_dst = join_dir_file(dst, fd.cFileName);
		if (!child_src || !child_dst) {
			if (child_src)
				LocalFree(child_src);
			if (child_dst)
				LocalFree(child_dst);
			fail(L"Build path");
			rc = -1;
			break;
		}
		if (move_entry(child_src, child_dst, fd.dwFileAttributes) != 0) {
			fail_path(child_src, L"Move");
			LocalFree(child_src);
			LocalFree(child_dst);
			rc = -1;
			break;
		}
		LocalFree(child_src);
		LocalFree(child_dst);
	} while (FindNextFileW(find, &fd));

	if (!rc) {
		err = GetLastError();
		if (err != ERROR_NO_MORE_FILES) {
			SetLastError(err);
			fail_path(src, L"List directory");
			rc = -1;
		}
	}
	FindClose(find);
	LocalFree(pattern);
	return rc;
}

static void help(void)
{
	fwprintf(stdout,
		L"moveto for Windows Version %hs\n"
		L"Move the contents of a source directory into a target directory.\n"
		L"Entries stay at the same level: srcdir\\file becomes targetdir\\file.\n"
		L"Source and target must be on the same volume (MoveFileEx rename).\n"
		L"Directories are merged recursively. Existing target files are overwritten.\n"
		L"\n"
		L"Usage: moveto <source directory> <target directory>\n"
		L"       moveto /?\n"
		L"\n"
		L"If the target directory does not exist, it is created.\n"
		L"Stdout stays empty during a move. On failure, stderr reports the error and the exit code is 1.\n"
		L"On success, the exit code is the number of overwritten files.\n",
		VERSION);
}

int main(void)
{
	int argc, rc = 1;
	LPWSTR *argv;
	LPWSTR src_full = NULL, dst_full = NULL;
	DWORD attr;

	_setmode(_fileno(stdout), _O_U8TEXT);
	_setmode(_fileno(stderr), _O_U8TEXT);

	argv = CommandLineToArgvW(GetCommandLineW(), &argc);
	if (!argv) {
		fwprintf(stderr, L"Usage: moveto <source directory> <target directory>\n");
		return 1;
	}
	if (argc == 2 && lstrcmpW(argv[1], L"/?") == 0) {
		help();
		LocalFree(argv);
		return 0;
	}
	if (argc != 3) {
		fwprintf(stderr, L"Usage: moveto <source directory> <target directory>\n");
		fwprintf(stderr, L"       moveto /?\n");
		LocalFree(argv);
		return 1;
	}

	src_full = full_path(argv[1]);
	if (!src_full) {
		fail(L"Resolve source");
		goto done;
	}
	attr = GetFileAttributesW(src_full);
	if (attr == INVALID_FILE_ATTRIBUTES) {
		fail_path(src_full, L"Source");
		goto done;
	}
	if (!(attr & FILE_ATTRIBUTE_DIRECTORY)) {
		fwprintf(stderr, L"Source is not a directory\n");
		goto done;
	}

	dst_full = full_path(argv[2]);
	if (!dst_full) {
		fail(L"Resolve target");
		goto done;
	}
	if (is_same_or_child(src_full, dst_full)) {
		fwprintf(stderr, L"Target is inside source directory\n");
		goto done;
	}
	attr = GetFileAttributesW(dst_full);
	if (attr != INVALID_FILE_ATTRIBUTES) {
		if (!(attr & FILE_ATTRIBUTE_DIRECTORY)) {
			fwprintf(stderr, L"Target is not a directory\n");
			goto done;
		}
	} else {
		DWORD e = GetLastError();

		if (e != ERROR_FILE_NOT_FOUND && e != ERROR_PATH_NOT_FOUND) {
			fail_path(dst_full, L"Target");
			goto done;
		}
		if (mkdir_p(dst_full) != 0) {
			fail_path(dst_full, L"Create directory");
			goto done;
		}
	}

	if (move_tree(src_full, dst_full) != 0)
		goto done;
	if (!RemoveDirectoryW(src_full)) {
		DWORD e = GetLastError();

		if (e != ERROR_DIR_NOT_EMPTY && e != ERROR_FILE_NOT_FOUND) {
			SetLastError(e);
			fail_path(src_full, L"Remove source directory");
			goto done;
		}
	}
	rc = g_overwrites;

done:
	if (src_full)
		LocalFree(src_full);
	if (dst_full)
		LocalFree(dst_full);
	if (argv)
		LocalFree(argv);
	return rc;
}
