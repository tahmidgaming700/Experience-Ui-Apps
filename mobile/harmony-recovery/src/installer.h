#ifndef HARMONY_INSTALLER_H
#define HARMONY_INSTALLER_H

typedef void (*install_progress_cb)(int percent, const char *msg);

int install_zip(const char *zip_path, install_progress_cb cb);
int install_verify_signature(const char *zip_path);

#endif
