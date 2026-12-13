/* Finder starts this executable with an arbitrary working directory. */
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <libgen.h>

int main(int argc, char **argv) {
    char executable[PATH_MAX], resolved[PATH_MAX];
    uint32_t length = sizeof(executable);
    if (_NSGetExecutablePath(executable, &length) || !realpath(executable, resolved))
        return EXIT_FAILURE;
    if (chdir(dirname(resolved)) || chdir("../Resources")) {
        perror("Opening app resources");
        return EXIT_FAILURE;
    }
    char *python = "python/bin/python3.13";
    char **args = calloc((size_t)argc + 6, sizeof(*args));
    if (!args) return EXIT_FAILURE;
    args[0] = python;
    args[1] = "-I";
    args[2] = "-B";
    args[3] = "server.py";
    args[4] = "--auto-exit";
    for (int i = 1; i < argc; i++) args[i + 4] = argv[i];
    setenv("TESLA_FOOTAGE_APP", "1", 1);
    execv(python, args);
    perror("Starting bundled Python");
    return EXIT_FAILURE;
}
