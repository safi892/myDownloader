#include <stdlib.h>
#include <unistd.h>
#include <string.h>

int main(int argc, char *argv[], char *envp[]) {
    char *app_dir = getenv("APP_DIR");
    char path[1024];
    char resources[1024];
    char lib[1024];
    char python_path[2048];
    char dyld_path[1024];
    char tcl_library[1024];
    char tk_library[1024];

    // Get current executable directory
    char self[1024];
    uint32_t size = sizeof(self);
    if (_NSGetExecutablePath(self, &size) != 0) return 1;
    
    // Resolve to real path
    char real[1024];
    realpath(self, real);
    
    // Get directory of executable
    char *last_slash = strrchr(real, '/');
    if (!last_slash) return 1;
    *last_slash = '\0';
    
    char *macos_dir = real;
    char *contents_dir = macos_dir;
    char *p = strrchr(macos_dir, '/');
    if (p) *p = '\0';  // go up from MacOS to Contents

    snprintf(resources, sizeof(resources), "%s/Resources", contents_dir);
    snprintf(lib, sizeof(lib), "%s/lib", contents_dir);
    snprintf(path, sizeof(path), "%s/MacOS/python3.13", contents_dir);
    snprintf(python_path, sizeof(python_path),
        "%s/lib/python3.13/site-packages:%s/lib/python3.13",
        contents_dir, contents_dir);
    snprintf(dyld_path, sizeof(dyld_path), "%s", lib);
    snprintf(tcl_library, sizeof(tcl_library), "%s/tcl8.6", lib);
    snprintf(tk_library, sizeof(tk_library), "%s/tk8.6", lib);

    setenv("PATH", "/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin", 1);
    setenv("PYTHONHOME", resources, 1);
    setenv("PYTHONPATH", python_path, 1);
    setenv("DYLD_LIBRARY_PATH", dyld_path, 1);
    setenv("TCL_LIBRARY", tcl_library, 1);
    setenv("TK_LIBRARY", tk_library, 1);

    char *args[] = {path, "-m", "simpledownloader.__main__", NULL};
    execv(path, args);
    return 1;
}
