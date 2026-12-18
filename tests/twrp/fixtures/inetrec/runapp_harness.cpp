// Test harness for the runapp action of twrp/inetrec/patches/0004-gui-runapp.patch.
// tests/twrp/test_inetrec.py cuts the added action code out of the patch, points its device and
// script paths into a scratch directory (BASE) and compiles it here against small stand-ins for
// the TWRP classes it uses. A fake ioctl() makes a plain file act as the framebuffer and a FIFO
// as an input device that reports the Power key.
#include <dirent.h>
#include <grp.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/input.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#include <linux/fb.h>

#include <map>
#include <string>

#ifndef BASE
#error BASE must name the scratch directory
#endif

#define TW_ACTION_BUSY "tw_busy"
#define LOGERR(...) fprintf(stderr, "E:" __VA_ARGS__)
#define LOGINFO(...) fprintf(stderr, "I:" __VA_ARGS__)

static std::map<std::string, std::string> vars;
struct DataManager {
	static void SetValue(const std::string& k, const std::string& v) { vars[k] = v; }
	static void SetValue(const std::string& k, int v) { vars[k] = std::to_string(v); }
	static int GetIntValue(const std::string& k) { return atoi(vars[k].c_str()); }
};
static std::string gui_parse_text(const std::string& s) { return s; }

struct FakeThread {
	bool running = false;
	bool busy() { return running; }
};
static FakeThread action_thread, cancel_thread;

static int ev_inits, ev_exits, input_resets, renders, unblanks;
static bool main_thread = true;
static void ev_exit(void) { ev_exits++; }
static int ev_init(void) { return ev_inits++; }
static bool gui_inetrec_on_main_thread(void) { return main_thread; }
static void gui_inetrec_input_reset(void) { input_resets++; }
static int gui_forceRender(void) { return renders++; }
struct BlankTimer {
	void resetTimerAndUnblank() { unblanks++; }
};
static BlankTimer blankTimer;

// fake ioctl: the framebuffer is a regular file, input devices are FIFOs reporting KEY_POWER
static struct fb_var_screeninfo fb_now;
static int fb_puts;
static int fake_ioctl(int fd, unsigned long req, void* arg)
{
	struct stat st;
	if (fstat(fd, &st) != 0)
		return -1;
	if (req == FBIOGET_VSCREENINFO && S_ISREG(st.st_mode)) {
		memcpy(arg, &fb_now, sizeof(fb_now));
		return 0;
	}
	if (req == FBIOPUT_VSCREENINFO && S_ISREG(st.st_mode)) {
		memcpy(&fb_now, arg, sizeof(fb_now));
		fb_puts++;
		return 0;
	}
	if (req == FBIOPAN_DISPLAY && S_ISREG(st.st_mode))
		return 0;
	if (S_ISFIFO(st.st_mode) && (req & ~(unsigned long)IOCSIZE_MASK) == (EVIOCGBIT(EV_KEY, 0) & ~(unsigned long)IOCSIZE_MASK)) {
		size_t len = _IOC_SIZE(req);
		memset(arg, 0, len);
		const size_t bits = 8 * sizeof(unsigned long);
		((unsigned long*)arg)[KEY_POWER / bits] |= 1UL << (KEY_POWER % bits);
		return (int)len;
	}
	errno = ENOTTY;
	return -1;
}
#define ioctl(fd, req, arg) fake_ioctl((fd), (unsigned long)(req), (void*)(arg))

class GUIAction {
public:
	int runapp(std::string arg);
};

#include "block.inc"

static void write_file(const char* path, const char* text, mode_t mode)
{
	FILE* f = fopen(path, "w");
	if (!f) {
		perror(path);
		exit(2);
	}
	fputs(text, f);
	fclose(f);
	chmod(path, mode);
}

static std::string slurp(const char* path)
{
	std::string s;
	FILE* f = fopen(path, "r");
	if (!f)
		return s;
	char buf[512];
	size_t n;
	while ((n = fread(buf, 1, sizeof(buf), f)) > 0)
		s.append(buf, n);
	fclose(f);
	return s;
}

#define CHECK(c) do { if (!(c)) { fprintf(stderr, "check failed line %d: %s\n", __LINE__, #c); exit(1); } } while (0)

static void engine(const char* body)
{
	// the action gives the engine a fixed PATH meant for recovery; the host's tools live elsewhere
	std::string text = std::string("echo \"path=$PATH home=${HOME-unset}\" > " BASE "/env\nPATH=/usr/bin:/bin\n") + body;
	write_file(BASE "/engine", text.c_str(), 0644);
}

static void* press_power(void* arg)
{
	int fd = *(int*)arg;
	struct input_event ev;
	memset(&ev, 0, sizeof(ev));
	usleep(300 * 1000);
	ev.type = EV_KEY;
	ev.code = KEY_POWER;
	ev.value = 1;
	if (write(fd, &ev, sizeof(ev)) != (ssize_t)sizeof(ev))
		perror("write");
	return NULL;
}

int main()
{
	GUIAction a;
	mkdir(BASE, 0700);
	mkdir(BASE "/input", 0700);
	write_file(BASE "/fb0", "", 0600);
	// rapp-run's place: the action runs "busybox sh <engine> app <name>"
	write_file(BASE "/fakebusybox", "#!/bin/sh\nshift\nexec /bin/sh \"$@\"\n", 0755);
	CHECK(mkfifo(BASE "/input/event3", 0600) == 0);
	int writer_keep = open(BASE "/input/event3", O_RDWR); // keeps the FIFO open for both ends
	CHECK(writer_keep >= 0);

	fb_now.xres = 1080;
	fb_now.yres = 2340;
	fb_now.yres_virtual = 4680;
	fb_now.yoffset = 2340;
	struct fb_var_screeninfo before = fb_now;

	// 1. names are checked
	const char* bad[] = { "", "../x", "Browser", "1app", "a b", "browser;reboot", "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" };
	for (const char* b : bad) {
		vars.clear();
		CHECK(a.runapp(b) == -1);
		CHECK(vars["tw_inetrec_app_rc"] == "refused");
	}
	CHECK(ev_exits == 0 && fb_puts == 0);

	// 2. not while a threaded action runs, and only in the GUI thread
	engine("echo ran > " BASE "/ran\nexit 0\n");
	action_thread.running = true;
	CHECK(a.runapp("browser") == -1);
	action_thread.running = false;
	vars["tw_busy"] = "1";
	CHECK(a.runapp("browser") == -1);
	vars["tw_busy"] = "0";
	main_thread = false;
	CHECK(a.runapp("browser") == -1);
	main_thread = true;
	CHECK(access(BASE "/ran", F_OK) != 0);

	// 3. a normal run: arguments, clean descriptors and environment, log, restore
	int leak = open(BASE "/fb0", O_RDONLY); // not close-on-exec: the child must not get it
	CHECK(leak >= 3);
	char body[2048];
	snprintf(body, sizeof(body),
		"echo \"args=$1 $2\" > " BASE "/ran\n"
		"[ -e /proc/$$/fd/%d ] && echo leaked >> " BASE "/ran\n"
		"[ \"$(awk '{print $6}' /proc/$$/stat)\" = \"$$\" ] && echo session >> " BASE "/ran\n"
		"echo to-the-log\n"
		"exit 3\n", leak);
	engine(body);
	int puts = fb_puts, exits = ev_exits, inits = ev_inits;
	CHECK(a.runapp("browser") == 0);
	close(leak);
	CHECK(vars["tw_inetrec_app_rc"] == "3");
	std::string ran = slurp(BASE "/ran");
	CHECK(ran.find("args=app browser\n") != std::string::npos);
	CHECK(ran.find("leaked") == std::string::npos);
	CHECK(ran.find("session\n") != std::string::npos);
	CHECK(slurp(BASE "/env") == "path=/inetrec/bin:/sbin:/system/bin home=unset\n");
	CHECK(slurp(BASE "/app.log") == "to-the-log\n");
	struct stat st;
	CHECK(stat(BASE "/app.log", &st) == 0 && (st.st_mode & 0777) == 0600);
	CHECK(ev_exits == exits + 1 && ev_inits == inits + 1);
	CHECK(input_resets == 1 && renders == 1);
	// the mode read before the app started is written back afterwards (the app may have flipped it)
	CHECK(fb_puts == puts + 1);
	CHECK(fb_now.yoffset == before.yoffset && fb_now.yres_virtual == before.yres_virtual);
	CHECK(fb_now.activate & FB_ACTIVATE_FORCE);

	// 4. a signal is reported as such
	engine("kill -TERM $$\nsleep 5\n");
	CHECK(a.runapp("browser") == 0);
	CHECK(vars["tw_inetrec_app_rc"] == "signal 15");

	// 5. holding Power for 3 seconds ends an app that hangs, with everything it started
	engine("sleep 60 &\necho $! > " BASE "/bg\nsleep 60\n");
	pthread_t t;
	pthread_create(&t, NULL, press_power, &writer_keep);
	struct timespec t0, t1;
	clock_gettime(CLOCK_MONOTONIC, &t0);
	CHECK(a.runapp("browser") == 0);
	clock_gettime(CLOCK_MONOTONIC, &t1);
	pthread_join(t, NULL);
	long ms = (t1.tv_sec - t0.tv_sec) * 1000 + (t1.tv_nsec - t0.tv_nsec) / 1000000;
	CHECK(vars["tw_inetrec_app_rc"] == "killed");
	CHECK(ms >= 3000 && ms < 8000);
	int bg = atoi(slurp(BASE "/bg").c_str());
	CHECK(bg > 0);
	for (int i = 0; i < 50 && kill(bg, 0) == 0; i++)
		usleep(20 * 1000); // the background child is killed; init (or a subreaper) reaps it
	char proc[64];
	snprintf(proc, sizeof(proc), "/proc/%d/stat", bg);
	std::string s = slurp(proc);
	CHECK(s.empty() || s.find(") Z ") != std::string::npos);

	CHECK(vars["tw_inetrec_app_left"] == "0");

	// 5b. (root only) an app process that left its process group (fork + setsid, as the app
	// user) is ended before TWRP takes the screen and the input back
	if (geteuid() == 0 && access("/usr/bin/setpriv", X_OK) == 0) {
		CHECK(!inetrec_app_user_alive());
		engine("/usr/bin/setpriv --reuid=10000 --regid=10000 --clear-groups -- /bin/sh -c '"
		       "setsid /bin/sh -c \"echo \\$\\$; exec sleep 60\" < /dev/null &' > " BASE "/escaped 2>&1\n"
		       "for i in 1 2 3 4 5 6 7 8 9 10; do [ -s " BASE "/escaped ] && break; sleep 0.2; done\n"
		       "exit 0\n");
		CHECK(a.runapp("browser") == 0);
		CHECK(vars["tw_inetrec_app_rc"] == "0");
		CHECK(vars["tw_inetrec_app_left"] == "0");
		int esc = atoi(slurp(BASE "/escaped").c_str());
		CHECK(esc > 0);
		CHECK(!inetrec_app_user_alive());
		snprintf(proc, sizeof(proc), "/proc/%d/stat", esc);
		s = slurp(proc);
		CHECK(s.empty() || s.find(") Z ") != std::string::npos);
		// one that is already running when an app is asked for is ended first
		pid_t stray = fork();
		if (stray == 0) {
			if (setgroups(0, NULL) == 0 && setresgid(10000, 10000, 10000) == 0 && setresuid(10000, 10000, 10000) == 0) {
				setsid();
				execl("/bin/sleep", "sleep", "60", (char*)NULL);
			}
			_exit(1);
		}
		usleep(200 * 1000);
		CHECK(inetrec_app_user_alive());
		engine("exit 0\n");
		CHECK(a.runapp("browser") == 0);
		CHECK(!inetrec_app_user_alive());
		int st = 0;
		CHECK(waitpid(stray, &st, 0) == stray && WIFSIGNALED(st) && WTERMSIG(st) == SIGKILL);
		fprintf(stderr, "I:escape checks ran\n");
	}

	// 6. a missing framebuffer refuses before anything starts
	unlink(BASE "/fb0");
	unlink(BASE "/ran");
	engine("echo ran > " BASE "/ran\n");
	CHECK(a.runapp("browser") == -1);
	CHECK(vars["tw_inetrec_app_rc"] == "refused");
	CHECK(access(BASE "/ran", F_OK) != 0);

	printf("ok\n");
	return 0;
}
