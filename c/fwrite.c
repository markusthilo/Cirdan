/* Write a string to a file.
 *
 * Usage: fwrite <string> <file>
 *
 * gcc -O2 -o fwrite c/fwrite.c
 */

#include <errno.h>
#include <stdio.h>
#include <string.h>

static void help(void)
{
	printf("Usage: fwrite <string> <file>\n"
		"Write <string> to <file>, creating or overwriting it.\n");
}

int main(int argc, char **argv)
{
	const char *text;
	FILE *fp;
	size_t len, n;

	if (argc != 3) {
		help();
		return argc == 2 && (strcmp(argv[1], "-h") == 0
			|| strcmp(argv[1], "--help") == 0) ? 0 : 1;
	}

	text = argv[1];
	len = strlen(text);
	fp = fopen(argv[2], "wb");
	if (!fp) {
		fprintf(stderr, "Open %s failed: %d\n", argv[2], errno);
		return 1;
	}
	n = fwrite(text, 1, len, fp);
	if (n != len || fflush(fp) != 0) {
		fprintf(stderr, "Write %s failed: %d\n", argv[2], errno);
		fclose(fp);
		return 1;
	}
	if (fclose(fp) != 0) {
		fprintf(stderr, "Close %s failed: %d\n", argv[2], errno);
		return 1;
	}
	return 0;
}
