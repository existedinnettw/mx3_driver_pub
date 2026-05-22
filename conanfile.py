import os
import re
import shlex

from conan import ConanFile
from conan.errors import ConanInvalidConfiguration
from conan.tools.files import copy, save


class Mx3DriverConan(ConanFile):
    name = "mx3-driver"
    version = "2.2.0"
    package_type = "application"

    license = "GPL-2.0-or-later"
    author = "MemryX Inc."
    url = "https://github.com/memryx/mx3_driver"
    description = "MemryX MX3 Linux kernel modules"
    topics = ("memryx", "mx3", "linux", "kernel", "module")

    settings = "os", "arch", "compiler", "build_type"

    exports_sources = (
        "README.md",
        "firmware/*",
        "kdriver/*",
    )

    def layout(self):
        self.folders.build = "build"
        self.folders.generators = os.path.join(self.folders.build, "generators")

    def requirements(self):
        self.requires("linux-kbuild-tree/[>=0]")

    def validate(self):
        if self.settings.os != "Linux":
            raise ConanInvalidConfiguration("mx3-driver can only build Linux kernel modules")

    def build(self):
        kbuild = self.dependencies["linux-kbuild-tree"]
        kernel_dir = kbuild.package_folder
        kernel_info = self._read_kernel_info(kernel_dir)

        kernelrelease = kernel_info.get("kernelrelease", "unknown")
        arch = kernel_info.get("arch") or self._kernel_arch
        cross_compile = self._cross_compile or kernel_info.get("cross_compile", "")
        include_dir = os.path.join(self.build_folder, "kdriver", "include")

        self._stage_sources()

        built_modules = []
        for module_name in ("usb", "pcie"):
            module_dir = os.path.join(self.build_folder, "kdriver", "linux", module_name)
            self.output.info(f"Building MX3 {module_name} kernel module for {kernelrelease}")
            self.run(
                self._make_command(
                    kernel_dir,
                    arch,
                    cross_compile,
                    "modules",
                    module_dir=module_dir,
                    extra_cflags=f"-I{include_dir}",
                ),
                cwd=module_dir,
            )
            built_modules.extend(self._find_built_modules(module_dir))

        if not built_modules:
            raise ConanInvalidConfiguration("Kernel module build completed without producing any .ko files")

        save(
            self,
            os.path.join(self.build_folder, "mx3-driver-kbuild-info.txt"),
            "\n".join(
                [
                    f"kernelrelease={kernelrelease}",
                    f"arch={arch}",
                    f"cross_compile={cross_compile}",
                    "modules=" + ",".join(os.path.basename(path) for path in built_modules),
                    "",
                ]
            ),
        )

    def package(self):
        kernel_info = self._read_kernel_info(self.dependencies["linux-kbuild-tree"].package_folder)
        kernelrelease = kernel_info.get("kernelrelease", "unknown")
        module_dst = os.path.join("lib", "modules", kernelrelease, "extra", "memryx")

        for module_name in ("usb", "pcie"):
            module_dir = os.path.join(self.build_folder, "kdriver", "linux", module_name)
            if os.path.isdir(module_dir):
                copy(self, "*.ko", src=module_dir, dst=os.path.join(self.package_folder, module_dst))

        copy(
            self,
            "mx3-driver-kbuild-info.txt",
            src=self.build_folder,
            dst=self.package_folder,
            keep_path=False,
        )
        copy(
            self,
            "60-memx-drivers.rules",
            src=os.path.join(self.source_folder, "kdriver"),
            dst=os.path.join(self.package_folder, "etc", "udev", "rules.d"),
            keep_path=False,
        )
        copy(
            self,
            "*",
            src=os.path.join(self.source_folder, "firmware"),
            dst=os.path.join(self.package_folder, "lib", "firmware"),
            keep_path=False,
        )

    def package_info(self):
        module_dir = os.path.join(self.package_folder, "lib", "modules")
        self.buildenv_info.define_path("MX3_DRIVER_MODULE_ROOT", module_dir)
        self.runenv_info.define_path("MX3_DRIVER_MODULE_ROOT", module_dir)

    def _stage_sources(self):
        copy(
            self,
            "*",
            src=os.path.join(self.source_folder, "kdriver"),
            dst=os.path.join(self.build_folder, "kdriver"),
        )
        copy(
            self,
            "*",
            src=os.path.join(self.source_folder, "kdriver", "include"),
            dst=os.path.join(self.build_folder, "kdriver", "linux", "include"),
        )

    def _make_command(self, kernel_dir, arch, cross_compile, target, module_dir=None, extra_cflags=None):
        jobs = self.conf.get("tools.build:jobs", default=None)
        args = [
            "make",
            "--no-print-directory",
            "-C",
            shlex.quote(kernel_dir),
        ]
        if jobs:
            args.append(f"-j{jobs}")
        if module_dir:
            args.append(f"M={shlex.quote(module_dir)}")
        args.extend(
            [
                f"ARCH={shlex.quote(str(arch))}",
                f"CROSS_COMPILE={shlex.quote(str(cross_compile))}",
                "CONFIG_FTRACE_MCOUNT_USE_CC=",
            ]
        )
        args.append("KBUILD_MODPOST_WARN=1")
        if extra_cflags:
            args.append(f"EXTRA_CFLAGS={shlex.quote(extra_cflags)}")
        args.append(target)
        return " ".join(args)

    def _read_kernel_info(self, kernel_dir):
        info_path = os.path.join(kernel_dir, "kbuild-tree-info.txt")
        info = {}
        if not os.path.isfile(info_path):
            return info
        with open(info_path, encoding="utf-8") as info_file:
            for line in info_file:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                info[key] = value
        return info

    def _find_built_modules(self, module_dir):
        modules = []
        for entry in os.listdir(module_dir):
            if entry.endswith(".ko"):
                modules.append(os.path.join(module_dir, entry))
        return sorted(modules)

    @property
    def _kernel_arch(self):
        arch = str(self.settings.arch)
        arch_map = {
            "x86": "x86",
            "x86_64": "x86",
            "armv5el": "arm",
            "armv5hf": "arm",
            "armv6": "arm",
            "armv7": "arm",
            "armv7hf": "arm",
            "armv8": "arm64",
            "armv8_32": "arm",
            "armv8.3": "arm64",
            "armv8.5": "arm64",
            "armv8.6": "arm64",
            "armv8.7": "arm64",
            "armv8.8": "arm64",
            "armv8.9": "arm64",
            "ppc32": "powerpc",
            "ppc64": "powerpc",
            "ppc64le": "powerpc",
            "riscv32": "riscv",
            "riscv64": "riscv",
            "s390": "s390",
            "s390x": "s390",
            "sparc": "sparc",
            "sparcv9": "sparc",
            "mips": "mips",
            "mips64": "mips",
        }
        if arch not in arch_map:
            raise ConanInvalidConfiguration(
                f"Cannot derive Linux ARCH from settings.arch={arch!r}; "
                "add this Conan architecture to the recipe arch map"
            )
        return arch_map[arch]

    @property
    def _cross_compile(self):
        c_compiler = self._compiler_executable("c")
        if not c_compiler:
            return ""
        return self._cross_compile_from_executable(c_compiler) or ""

    def _compiler_executable(self, language):
        executables = self.conf.get("tools.build:compiler_executables", default={})
        if not executables or not hasattr(executables, "get"):
            return None
        return executables.get(language)

    def _cross_compile_from_executable(self, c_compiler):
        directory = os.path.dirname(c_compiler)
        executable = os.path.basename(c_compiler)
        match = re.match(r"^(.+?)(?:gcc|cc)(?:-\d+(?:\.\d+)*)?$", executable)
        if not match:
            return None
        prefix = match.group(1)
        if directory:
            return os.path.join(directory, prefix)
        return prefix
