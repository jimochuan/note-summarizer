"""老式 .doc 解析器：Win32COM 调用本机 Word/WPS 提取纯文本
（.doc 是二进制格式，python-docx 只支持 .docx，需借助本机 Office 转换）
"""
import os
import shutil
import tempfile


def parse_doc(file_path: str) -> str:
    """解析老式 Word .doc，返回纯文本。

    - 先复制一份临时副本再打开，避免原文件被 Word/WPS 锁定时弹窗/失败
    - 优先 Word.Application，失败回退 WPS (KWPS.Application)
    - DispatchEx 创建独立 COM 实例，不影响用户已打开的 Word 文档
    - 只读打开，禁宏、禁提示，不修改原文件
    """
    import win32com.client as win32

    if not os.path.exists(file_path):
        raise FileNotFoundError(file_path)

    # --- 复制到临时副本，规避原文件锁 ---
    suffix = os.path.splitext(file_path)[1] or ".doc"
    tmp_path = None
    fd, tmp_path = tempfile.mkstemp(suffix=suffix)
    os.close(fd)
    try:
        shutil.copy2(file_path, tmp_path)
    except Exception:
        try:
            os.remove(tmp_path)
        except Exception:
            pass
        raise

    last_err = None
    try:
        for progid in ("Word.Application", "KWPS.Application"):
            app = None
            try:
                try:
                    app = win32.DispatchEx(progid)  # 独立实例
                except Exception:
                    app = win32.Dispatch(progid)
                for attr, val in (("Visible", False), ("DisplayAlerts", 0),
                                  ("AutomationSecurity", 3)):  # 3=禁宏
                    try:
                        setattr(app, attr, val)
                    except Exception:
                        pass
                doc = app.Documents.Open(tmp_path, ReadOnly=True, AddToRecentFiles=False)
                text = (doc.Content.Text or "").strip()
                doc.Close(False)
                try:
                    app.Quit()
                except Exception:
                    pass
                if not text:
                    raise ValueError("文档无文本内容")
                return text
            except Exception as e:
                last_err = e
                if app is not None:
                    try:
                        app.Quit()
                    except Exception:
                        pass
        raise ValueError(f"解析 .doc 失败（Word/WPS COM 均失败）: {last_err}")
    finally:
        if tmp_path:
            try:
                os.remove(tmp_path)
            except Exception:
                pass
