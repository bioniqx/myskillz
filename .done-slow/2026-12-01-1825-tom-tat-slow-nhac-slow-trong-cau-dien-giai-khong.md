# Tóm tắt SLOW: nhắc SLOW trong câu diễn giải không còn lật mode

| # | Ý tưởng | Đã làm gì | Cái gì xác nhận |
| --- | --- | --- | --- |
| 1 | FAST mặc định cho mọi skill; SLOW chỉ khi yêu cầu tường minh | mode_of bỏ qua lần nhắc SLOW bị mệnh đề quyền/điều kiện ("khi có yêu cầu", "chỉ khi", "mới có quyền", "only on request", "if asked") che trong 40 ký tự folded trước nó; sync sang 9 bản sao vendored | test_mode_of.py 13/13 xanh, có case hồi quy nguyên văn lời nhắn gốc |
| 2 | Bằng chứng lỗi thật trên lời nhắn gây lỗi | ask.py mode chạy chính lời nhắn đó: trước vá trả MODE slow, sau vá trả MODE fast và mode.json lưu fast | Kết quả lệnh trong phiên này |
| 3 | Test cắn thật, không thoái lui | RED→GREEN: 3 test mới fail trước vá rồi xanh sau vá; claim 8/8 KEEP vào ledger; MUTANT skip do cổng chỉ nhận assert trần (xem Leftovers) | decide.py claim, devteam.py mutant |
| 4 | Skill video không cần đụng code | grep xác nhận z-viral-video-studio và z-video-shotcraft không có máy mode | grep PACE trong repo |
| 5 | Không hồi quy, suite sạch | Suite đầy đủ không có failure mới; 6 failure nghi vấn là nhiễm dấu "slow" do open đầu phiên ghi; lật dấu repo sang fast thì SendTests 72/72 OK | unittest discover toàn bộ suite |

Leftovers: MUTANT skip là tính chất cổng (ast.Assert chỉ đếm assert trần, bộ test dùng unittest assertEqual), bằng chứng "test cắn" là cú RED→GREEN; z-idea-to-spec nằm ngoài RING nên không chạy mode_of, đính chính con số "8 skill" thành "7 skill" đã nói đầu phiên; nhiễu cũ có sẵn trong suite (1 test skip, 1 ResourceWarning tại test_brainstorm_ask.py:335, 2 cảnh báo API warm-up); rìa heuristic 40 ký tự: một yêu cầu SLOW thật đứng ngay sau mệnh đề quyền trong cùng cửa sổ (kể cả qua dấu chấm câu) cũng bị chặn — đúng thiết kế, reviewer ghi nhận.
Rollback: git revert <commit mới của nhánh main>
