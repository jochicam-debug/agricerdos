import subprocess


def get_git_diff():
    result = subprocess.run(
        ["git", "diff", "HEAD~1"],
        capture_output=True,
        text=True
    )
    return result.stdout


def get_changed_files():
    result = subprocess.run(
        ["git", "diff", "--name-only", "HEAD~1"],
        capture_output=True,
        text=True
    )
    return result.stdout


def main():
    print("🔍 Analizando cambios...\n")

    diff = get_git_diff()
    files = get_changed_files()

    print("📂 Archivos modificados:")
    print(files)

    print("\n🧾 Cambios detectados (diff):")
    print(diff[:2000])  # mostramos solo un pedazo


if __name__ == "__main__":
    main()