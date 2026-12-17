/* Move the contents of a source directory into a target directory.
 * Entries stay at the same level: srcdir/file becomes targetdir/file.
 * Source and target are on the same filesystem; moves use renameat(2).
 * Directories are merged recursively. Existing target files are overwritten
 * without asking. The exit code is the number of overwritten files (capped
 * at 255). On the first failure, the process aborts and reports to stderr.
 * If the target directory does not exist, it is created. Stdout stays empty.
 *
 * gcc -O2 -o moveto c/moveto_lin.c
 */

#define VERSION "1.0.0-2026-12-15"

#define _GNU_SOURCE
#define _FILE_OFFSET_BITS 64

#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static int g_overwrites;

static void fail(const char *what)
{
	fprintf(stderr, "%s failed: %d\n", what, errno);
}

static void fail_path(const char *path, const char *what)
{
	fprintf(stderr, "%s: %s failed: %d\n", path, what, errno);
}

static char *join_dir_file(const char *dir, const char *name)
{
	size_t dlen = strlen(dir);
	size_t nlen = strlen(name);
	int sep = !(dlen == 0 || dir[dlen - 1] == '/');
	char *out = malloc(dlen + (size_t)sep + nlen + 1);

	if (!out)
		return NULL;
	memcpy(out, dir, dlen);
	if (sep)
		out[dlen] = '/';
	memcpy(out + dlen + (size_t)sep, name, nlen + 1);
	return out;
}

static void strip_dir_slash(char *path)
{
	size_t n = strlen(path);

	while (n > 1 && path[n - 1] == '/')
		path[--n] = 0;
}

static int is_same_or_child(const char *parent, const char *child)
{
	size_t plen = strlen(parent);
	size_t clen = strlen(child);

	if (plen == 1 && parent[0] == '/')
		return 1;
	if (clen < plen || memcmp(parent, child, plen) != 0)
		return 0;
	return clen == plen || child[plen] == '/';
}

static char *full_path(const char *path)
{
	char *out = realpath(path, NULL);
	char *tmp, *slash, *parent, *name, *joined;
	char cwd[4096];

	if (out) {
		strip_dir_slash(out);
		return out;
	}
	if (errno != ENOENT)
		return NULL;
	tmp = strdup(path);
	if (!tmp)
		return NULL;
	strip_dir_slash(tmp);
	slash = strrchr(tmp, '/');
	if (!slash) {
		if (!getcwd(cwd, sizeof(cwd))) {
			free(tmp);
			return NULL;
		}
		joined = join_dir_file(cwd, tmp);
		free(tmp);
		return joined;
	}
	name = slash + 1;
	if (slash == tmp)
		parent = strdup("/");
	else {
		*slash = 0;
		parent = realpath(tmp, NULL);
	}
	if (!parent) {
		free(tmp);
		return NULL;
	}
	joined = join_dir_file(parent, name);
	free(parent);
	free(tmp);
	return joined;
}

static int mkdir_p(const char *path)
{
	char *tmp;
	size_t i, n;

	if (mkdir(path, 0777) == 0 || errno == EEXIST)
		return 0;
	if (errno != ENOENT)
		return -1;
	tmp = strdup(path);
	if (!tmp)
		return -1;
	n = strlen(tmp);
	for (i = 1; i < n; i++) {
		if (tmp[i] != '/')
			continue;
		tmp[i] = 0;
		if (mkdir(tmp, 0777) != 0 && errno != EEXIST) {
			free(tmp);
			return -1;
		}
		tmp[i] = '/';
	}
	if (mkdir(tmp, 0777) != 0 && errno != EEXIST) {
		free(tmp);
		return -1;
	}
	free(tmp);
	return 0;
}

static int is_dir_type(unsigned char type, int dirfd, const char *name, int *is_dir)
{
	struct stat st;

	if (type == DT_DIR) {
		*is_dir = 1;
		return 0;
	}
	if (type == DT_REG || type == DT_LNK || type == DT_BLK
		|| type == DT_CHR || type == DT_FIFO || type == DT_SOCK) {
		*is_dir = 0;
		return 0;
	}
	if (fstatat(dirfd, name, &st, AT_SYMLINK_NOFOLLOW) != 0)
		return -1;
	*is_dir = S_ISDIR(st.st_mode) && !S_ISLNK(st.st_mode);
	return 0;
}

static int move_tree_fd(int src_fd, int dst_fd, const char *src_path, const char *dst_path);

static int move_dir_entry(int src_fd, int dst_fd, const char *name,
	const char *src_path, const char *dst_path)
{
	int child_src = -1, child_dst = -1;
	char *child_src_path = NULL, *child_dst_path = NULL;
	int rc = -1;

	child_dst = openat(dst_fd, name, O_RDONLY | O_DIRECTORY | O_NOFOLLOW);
	if (child_dst >= 0) {
		child_src = openat(src_fd, name, O_RDONLY | O_DIRECTORY | O_NOFOLLOW);
		if (child_src < 0)
			goto done;
		child_src_path = join_dir_file(src_path, name);
		child_dst_path = join_dir_file(dst_path, name);
		if (!child_src_path || !child_dst_path) {
			errno = ENOMEM;
			goto done;
		}
		if (move_tree_fd(child_src, child_dst, child_src_path, child_dst_path) != 0)
			goto done;
		if (unlinkat(src_fd, name, AT_REMOVEDIR) != 0)
			goto done;
		rc = 0;
		goto done;
	}
	if (errno != ENOENT && errno != ENOTDIR)
		goto done;
	if (errno == ENOTDIR) {
		errno = ENOTDIR;
		goto done;
	}
	if (renameat(src_fd, name, dst_fd, name) == 0) {
		rc = 0;
		goto done;
	}
done:
	if (child_src >= 0)
		close(child_src);
	if (child_dst >= 0)
		close(child_dst);
	free(child_src_path);
	free(child_dst_path);
	return rc;
}

static int move_file_entry(int src_fd, int dst_fd, const char *name)
{
	struct stat st;

	if (fstatat(dst_fd, name, &st, AT_SYMLINK_NOFOLLOW) == 0) {
		if (S_ISDIR(st.st_mode)) {
			errno = EISDIR;
			return -1;
		}
		g_overwrites++;
	} else if (errno != ENOENT) {
		return -1;
	}
	return renameat(src_fd, name, dst_fd, name);
}

static int move_tree_fd(int src_fd, int dst_fd, const char *src_path, const char *dst_path)
{
	DIR *dir;
	struct dirent *de;
	int dup_fd, rc = 0;

	dup_fd = dup(src_fd);
	if (dup_fd < 0) {
		fail_path(src_path, "List directory");
		return -1;
	}
	dir = fdopendir(dup_fd);
	if (!dir) {
		close(dup_fd);
		fail_path(src_path, "List directory");
		return -1;
	}
	errno = 0;
	while ((de = readdir(dir)) != NULL) {
		int is_dir;
		char *child_src_path;

		if (de->d_name[0] == '.' && (de->d_name[1] == 0
			|| (de->d_name[1] == '.' && de->d_name[2] == 0)))
			continue;
		if (is_dir_type(de->d_type, src_fd, de->d_name, &is_dir) != 0) {
			child_src_path = join_dir_file(src_path, de->d_name);
			fail_path(child_src_path ? child_src_path : de->d_name, "Stat");
			free(child_src_path);
			rc = -1;
			break;
		}
		if (is_dir) {
			if (move_dir_entry(src_fd, dst_fd, de->d_name, src_path, dst_path) != 0) {
				child_src_path = join_dir_file(src_path, de->d_name);
				fail_path(child_src_path ? child_src_path : de->d_name, "Move");
				free(child_src_path);
				rc = -1;
				break;
			}
		} else if (move_file_entry(src_fd, dst_fd, de->d_name) != 0) {
			child_src_path = join_dir_file(src_path, de->d_name);
			fail_path(child_src_path ? child_src_path : de->d_name, "Move");
			free(child_src_path);
			rc = -1;
			break;
		}
		errno = 0;
	}
	if (!rc && errno) {
		fail_path(src_path, "List directory");
		rc = -1;
	}
	closedir(dir);
	return rc;
}

static int move_tree(const char *src, const char *dst)
{
	int src_fd = -1, dst_fd = -1, rc = -1;

	src_fd = open(src, O_RDONLY | O_DIRECTORY);
	if (src_fd < 0) {
		fail_path(src, "Open source");
		return -1;
	}
	dst_fd = open(dst, O_RDONLY | O_DIRECTORY);
	if (dst_fd < 0) {
		fail_path(dst, "Open target");
		close(src_fd);
		return -1;
	}
	rc = move_tree_fd(src_fd, dst_fd, src, dst);
	close(src_fd);
	close(dst_fd);
	return rc;
}

static void help(void)
{
	printf("moveto for Linux Version %s\n"
		"Move the contents of a source directory into a target directory.\n"
		"Entries stay at the same level: srcdir/file becomes targetdir/file.\n"
		"Source and target must be on the same filesystem (renameat).\n"
		"Directories are merged recursively. Existing target files are overwritten.\n"
		"\n"
		"Usage: moveto <source directory> <target directory>\n"
		"       moveto -h\n"
		"\n"
		"If the target directory does not exist, it is created.\n"
		"Stdout stays empty. On failure, stderr reports the error and the exit code is 1.\n"
		"On success, the exit code is the number of overwritten files (capped at 255).\n",
		VERSION);
}

static int is_help_arg(const char *arg)
{
	return strcmp(arg, "-h") == 0 || strcmp(arg, "--help") == 0 || strcmp(arg, "/?") == 0;
}

int main(int argc, char **argv)
{
	char *src_full = NULL, *dst_full = NULL;
	struct stat st;
	int rc = 1;

	if (argc == 2 && is_help_arg(argv[1])) {
		help();
		return 0;
	}
	if (argc != 3) {
		fprintf(stderr, "Usage: moveto <source directory> <target directory>\n");
		fprintf(stderr, "       moveto -h\n");
		return 1;
	}

	src_full = full_path(argv[1]);
	if (!src_full) {
		fail("Resolve source");
		goto done;
	}
	if (stat(src_full, &st) != 0) {
		fail_path(src_full, "Source");
		goto done;
	}
	if (!S_ISDIR(st.st_mode)) {
		fprintf(stderr, "Source is not a directory\n");
		goto done;
	}

	dst_full = full_path(argv[2]);
	if (!dst_full) {
		/* Nested missing path: create parents, then resolve */
		if (mkdir_p(argv[2]) != 0) {
			fail("Resolve target");
			goto done;
		}
		dst_full = full_path(argv[2]);
		if (!dst_full) {
			fail("Resolve target");
			goto done;
		}
	}
	if (is_same_or_child(src_full, dst_full)) {
		fprintf(stderr, "Target is inside source directory\n");
		goto done;
	}
	if (stat(dst_full, &st) == 0) {
		if (!S_ISDIR(st.st_mode)) {
			fprintf(stderr, "Target is not a directory\n");
			goto done;
		}
	} else if (errno != ENOENT) {
		fail_path(dst_full, "Target");
		goto done;
	} else if (mkdir_p(dst_full) != 0) {
		fail_path(dst_full, "Create directory");
		goto done;
	}

	if (move_tree(src_full, dst_full) != 0)
		goto done;
	if (rmdir(src_full) != 0 && errno != ENOTEMPTY && errno != ENOENT) {
		fail_path(src_full, "Remove source directory");
		goto done;
	}
	rc = g_overwrites > 255 ? 255 : g_overwrites;

done:
	free(src_full);
	free(dst_full);
	return rc;
}
