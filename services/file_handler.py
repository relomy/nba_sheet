import os


def file_exists(filename):
    return os.path.isfile(filename)


def save_to_file(filename, content):
    with open(filename, "w", encoding="utf-8") as outfile:
        outfile.write(content)


def load_from_file(filename):
    with open(filename, "r", encoding="utf-8") as infile:
        return infile.read()
