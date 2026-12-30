#ifndef HARMONY_ADB_SIDELOAD_H
#define HARMONY_ADB_SIDELOAD_H

#include "installer.h"

int start_sideload(install_progress_cb cb);
int stop_sideload(void);

#endif
