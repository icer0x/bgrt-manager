#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <string>
#include <unistd.h>
#include <vector>

int main(int argc, char **argv) {
    char executable_path[4096];
    const ssize_t length = readlink("/proc/self/exe", executable_path, sizeof(executable_path) - 1);
    if (length < 0) {
        std::fprintf(stderr, "BGRT Manager: cannot locate executable: %s\n", std::strerror(errno));
        return 1;
    }
    executable_path[length] = '\0';

    const std::filesystem::path project_directory =
        std::filesystem::path(executable_path).parent_path();
    const std::filesystem::path development_application =
        project_directory / "src" / "bgrt_manager" / "app.py";
    const std::filesystem::path installed_application =
        project_directory / ".." / "lib" / "bgrt-manager" / "bgrt_manager" / "app.py";
    const std::filesystem::path application =
        std::filesystem::is_regular_file(development_application)
            ? development_application
            : installed_application;
    if (!std::filesystem::is_regular_file(application)) {
        std::fprintf(stderr, "BGRT Manager: application source not found: %s\n", application.c_str());
        return 1;
    }

    std::vector<char *> arguments;
    arguments.reserve(static_cast<std::size_t>(argc) + 2);
    arguments.push_back(const_cast<char *>("python3"));
    arguments.push_back(const_cast<char *>(application.c_str()));
    for (int index = 1; index < argc; ++index) {
        arguments.push_back(argv[index]);
    }
    arguments.push_back(nullptr);

    execvp(arguments[0], arguments.data());
    std::fprintf(stderr, "BGRT Manager: could not start Python: %s\n", std::strerror(errno));
    return 1;
}
