import os
import shutil
import subprocess
from pathlib import Path


def run_process(command):
    result = subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode != 0:
        message = result.stderr.strip() or result.stdout.strip() or f"команда завершилась с кодом {result.returncode}"
        raise RuntimeError(message)
    return result


def invoke_function(output_dir, class_name, function_name, arguments):
    java = shutil.which("java")
    if java is None:
        raise RuntimeError("не найден java; установите JDK 11 или новее")
    output_dir = Path(output_dir).resolve()
    classpath = os.pathsep.join([str(output_dir), str(output_dir / "funny-runtime.jar")])
    command = [java, "-cp", classpath, "FunnyRunner", class_name, function_name]
    command.extend(arguments)
    return run_process(command)
