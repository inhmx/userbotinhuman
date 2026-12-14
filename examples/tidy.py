COMMAND = "x_tidy"
NAME = "Чистый список"


def transform(text):
    return bullets(unique(trim(text)))
