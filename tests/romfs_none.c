/* host/romfs.h for a test over real folders: nothing is mounted, as in an extracted, Copy or Link game folder */
#include "romfs.h"

int hos_romfs_indexed(const char *path) { (void)path; return 0; }
int hos_romfs_stat(const char *path, uint64_t *size) { (void)path; (void)size; return 0; }
int hos_romfs_spelling(const char *path, char *rel, size_t cap) { (void)path; (void)rel; (void)cap; return 0; }
int hos_romfs_list(const char *path, HosRomfsVisit fn, void *arg) { (void)path; (void)fn; (void)arg; return -1; }
uint8_t *hos_romfs_read(const char *path, size_t *n, size_t limit) { (void)path; (void)n; (void)limit; return NULL; }
int64_t hos_romfs_head(const char *path, void *buf, size_t n, uint64_t *size) { (void)path; (void)buf; (void)n; (void)size; return -1; }
