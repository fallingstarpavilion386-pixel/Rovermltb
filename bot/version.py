# This file is a part of Rovermltb (github.com/YOUR_USERNAME/Rovermltb)

def get_version() -> str:
    MAJOR = "1"
    MINOR = "1"
    PATCH = "1"
    return f"v{MAJOR}.{MINOR}.{PATCH}"

if __name__ == "__main__":
    print(get_version())
