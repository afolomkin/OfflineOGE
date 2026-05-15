f = open("9.txt").read()

for i in f.split("\n"):
    s = list(map(int, i.split()))

    if s != sorted(s):
        continue

    ch = len([j for j in s if not j % 2])
    nc = len([j for j in s if j % 2])
    if not ch == nc:
        continue

    if len(set(s)) != len(s):
        continue

    print(s, sum(s))
