"""Chạy trong Bash console của PythonAnywhere, SAU KHI đã tạo web app (Manual configuration).

Cách dùng:
    python setup_web.py                 # script sẽ hỏi bạn nhập mã mời
    python setup_web.py ma-cua-toi      # hoặc truyền mã mời thẳng vào lệnh
Chạy lại bất cứ lúc nào để ĐỔI mã mời (nhớ bấm Reload ở tab Web sau đó).
"""
import getpass, re, secrets, sys
from pathlib import Path

CODE_OK = re.compile(r"[A-Za-z0-9._@-]{4,40}")  # chỉ chữ, số, . _ @ - (tránh làm hỏng file app)
LINE = re.compile(r'^INVITE_CODE = ".*?"', re.M)

def find_app(home):
    """Tìm file app trong ~/mysite hoặc ~ (chấp nhận app.py hoặc app1.py)."""
    for folder in (home / "mysite", home):
        for name in ("app.py", "app1.py"):
            if (folder / name).exists():
                return folder / name
    raise SystemExit("Không thấy app.py (hoặc app1.py). Hãy tải nó lên ở tab Files.")

def setup(home, user, www, invite=None):
    app = find_app(home)
    wsgi = www / f"{user.lower()}_pythonanywhere_com_wsgi.py"
    if not wsgi.exists():
        raise SystemExit("Chưa có web app. Vào tab Web > Add a new web app > Manual configuration trước.")
    code = app.read_text(encoding="utf-8")
    if not LINE.search(code):
        raise SystemExit(f"Không thấy dòng INVITE_CODE trong {app.name}.")
    if invite is None:                       # không chọn mã: giữ mã hiện có, nếu còn mã mặc định thì tạo ngẫu nhiên
        invite = LINE.search(code).group(0).split('"')[1]
        if invite == "doi-ma-nay":
            invite = secrets.token_hex(4)
    if not CODE_OK.fullmatch(invite):
        raise SystemExit("Mã mời phải dài 4-40 ký tự, chỉ gồm chữ, số, dấu chấm, @, gạch ngang hoặc gạch dưới (không dấu, không khoảng trắng).")
    app.write_text(LINE.sub(lambda m: f'INVITE_CODE = "{invite}"', code, count=1), encoding="utf-8")
    wsgi.write_text(f'import sys\nsys.path.insert(0, "{app.parent}")\nfrom {app.stem} import application\n', encoding="utf-8")
    print("XONG! Vào tab Web và bấm Reload.")
    print(f"Link:   https://{user.lower()}.pythonanywhere.com")
    print(f"Mã mời: {invite}")

if __name__ == "__main__":
    if len(sys.argv) > 1:
        chosen = sys.argv[1].strip()
    else:
        chosen = input("Nhập mã mời bạn muốn đặt (Enter = giữ mã hiện tại / tạo ngẫu nhiên nếu chưa đổi): ").strip()
    setup(Path.home(), getpass.getuser(), Path("/var/www"), chosen or None)
