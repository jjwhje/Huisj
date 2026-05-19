from flask import Flask, request, jsonify
import requests, json, time, threading
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
from protobuf_decoder.protobuf_decoder import Parser
from byte import Encrypt_ID, encrypt_api
from concurrent.futures import ThreadPoolExecutor
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from google.protobuf.json_format import MessageToDict
import AccountPersonalShow_pb2

app = Flask(__name__)

key = b"Yg&tc%DEuh6%Zc^8"
iv = b"6oyZDr22E3ychjM%"

all_tokens = []
token_status = {"is_getting": False, "count": 0, "total": 0, "success": 0}

def parse_results(parsed_results):
    result_dict = {}
    for result in parsed_results:
        if result.field not in result_dict:
            result_dict[result.field] = []
        field_data = {}
        if result.wire_type in ["varint", "string", "bytes"]:
            field_data = result.data
        elif result.wire_type == "length_delimited":
            field_data = parse_results(result.data.results)
        result_dict[result.field].append(field_data)
    return {key: value[0] if len(value) == 1 else value for key, value in result_dict.items()}

def protobuf_dec(hex_str):
    try:
        return json.loads(json.dumps(parse_results(Parser().parse(hex_str)), ensure_ascii=False))
    except:
        return {}

def encrypt_api_ff(hex_data):
    try:
        plain_text = bytes.fromhex(hex_data)
        cipher = AES.new(key, AES.MODE_CBC, iv)
        cipher_text = cipher.encrypt(pad(plain_text, AES.block_size))
        return cipher_text.hex()
    except:
        return ""

def get_jwt_tokens():
    global token_status, all_tokens

    try:
        with open("accounts.txt", "r") as f:
            accounts = [line.strip() for line in f if ":" in line]
    except Exception as e:
        print(f"[!] Lỗi ku accounts.txt: {e}")
        return

    token_status.update({
        "is_getting": True,
        "count": 0,
        "total": len(accounts),
        "success": 0
    })
    
    tokens = []
    lock = threading.Lock()
    print(f"\n🚀 Get token cho {len(accounts)} acc...\n")
    def worker(line):
        uid, password = line.split(":", 1)
        try:
            url = f"https://jwt-convert.vercel.app/jwt?uid={uid}&password={password}"
            res = requests.get(url, timeout=10)
            with lock:
                token_status["count"] += 1
            if res.status_code == 200:
                js = res.json()
                if "token" in js:
                    with lock:
                        tokens.append(("vn", js["token"]))
                        token_status["success"] += 1
                    print(f"✅ {uid} OK ({token_status['count']}/{token_status['total']})")

        except Exception as e:
            print(f"❌ {uid}: {e}")

    with ThreadPoolExecutor(max_workers=50) as executor:
        executor.map(worker, accounts)
    all_tokens = tokens
    token_status["is_getting"] = False
    print(f"\n🎯 Tổng token thành công: {token_status['success']}\n")

def run_get_token_periodically():
    while True:
        token_status["last_run"] = time.time()
        get_jwt_tokens()
        token_status["next_run"] = time.time() + (5 * 60 * 60)
        time.sleep(5 * 60 * 60)

session = requests.Session()
retry_strategy = Retry(total=2, backoff_factor=0.1, status_forcelist=[429, 500, 502, 503, 504])
adapter = HTTPAdapter(pool_connections=100, pool_maxsize=100, max_retries=retry_strategy)
session.mount("https://", adapter)


def get_account_info_protobuf(uid, token):
    try:
        encrypted_id = Encrypt_ID(uid)
        payload = f"08{encrypted_id}10" + "01"
        encrypted = encrypt_api_ff(payload)
        url = "https://clientbp.ggblueshark.com/GetPlayerPersonalShow"
        headers = {
            "Authorization": f"Bearer {token}",
            "ReleaseVersion": "OB52",
            "X-Unity-Version": "2018.4.11f1",
            "X-GA": "v1 1"
        }
        res = session.post(url, headers=headers, data=bytes.fromhex(encrypted), timeout=5)
        if res.status_code != 200:
            return None
        pb = AccountPersonalShow_pb2.AccountPersonalShowInfo()
        pb.ParseFromString(res.content)
        data = MessageToDict(pb, preserving_proto_field_name=True)
        return data
    except Exception as e:
        print("Get info error:", e)
    return None
    
def send_friend_request(uid, token, region, results_lock, results):
    try:
        encrypted_id = Encrypt_ID(uid)
        payload = f"08a7c4839f1e10{encrypted_id}1801"
        encrypted_payload = encrypt_api(payload)
        url = "https://clientbp.ggblueshark.com/RequestAddingFriend"
        headers = {
            "Authorization": f"Bearer {token}",
            "ReleaseVersion": "OB52",
            "X-Unity-Version": "2018.4.11f1",
            "X-GA": "v1 1",
            "Connection": "keep-alive",
        }

        response = session.post(url, headers=headers, data=bytes.fromhex(encrypted_payload), timeout=3)
        with results_lock:
            if response.status_code == 200:
                results["thanhcong"] += 1
            else:
                results["thatbai"] += 1
    except:
        with results_lock:
            results["thatbai"] += 1

@app.route("/info", methods=["GET"])
def info():
    uid = request.args.get("uid")
    if not uid:
        return jsonify({"error": "Thiếu UID"}), 400
    if not all_tokens:
        return jsonify({"error": "Chưa có token"}), 500
    token = all_tokens[0][1]
    data = get_account_info_protobuf(uid, token)
    if not data:
        return jsonify({"error": "Không lấy được info"}), 500
    data["Owners"] = [" • @cdanhdev •"]
    return jsonify(data)
    
@app.route("/spam", methods=["GET"])
def spam():
    uid = request.args.get("uid")
    server = request.args.get("server", "vn")
    if not uid:
        return jsonify({"error": "Thiếu tham số UID"}), 400
    if token_status["is_getting"]:
        percent = round(
            (token_status["count"] / token_status["total"]) * 100, 2
        ) if token_status["total"] > 0 else 0
        next_time = token_status.get("next_run", 0)
        if next_time > time.time():
            remain = int(next_time - time.time())
            remain_h = remain // 3600
            remain_m = (remain % 3600) // 60
            remain_str = f"{remain_h}h {remain_m}m"
        else:
            remain_str = "Đang cập nhật..."
        return jsonify({
            "status": "Đang lấy token...",
            "đã_lấy": f"{token_status['count']}/{token_status['total']}",
            "hoàn_thành": f"{percent}%",
            "thành_công": token_status["success"],
            "Đang Tiến Hành Get Token": True,
            "api_sẽ_chạy_lại_sau": remain_str
        })

    if not all_tokens:
        return jsonify({"error": "Chưa có token khả dụng"}), 500
    tokens = all_tokens
    start_time = time.time()
    acc_info = None
    try:
        r = requests.get(f"http://127.0.0.1:5000/info?uid={uid}", timeout=5)
        if r.status_code == 200:
            data = r.json()
            basic = data.get("basic_info", {})
            acc_info = {
                "Account Level": basic.get("level", 0),
                "Account Likes": basic.get("liked", 0),
                "Account Name": basic.get("nickname", "Unknown"),
                "Account Region": basic.get("region", server.upper()),
                "Account UID": basic.get("account_id", uid)
            }

    except Exception as e:
        print("Info API lỗi:", e)
        
    results = {"thanhcong": 0, "thatbai": 0}
    results_lock = threading.Lock()
    threads = []
    for region, token in tokens[:100]:
        t = threading.Thread(target=send_friend_request, args=(uid, token, region, results_lock, results))
        t.start()
        threads.append(t)
    for t in threads:
        t.join()
    end_time = time.time()
    return jsonify({
        "result": {
            "API": {
                "speeds": f"{round(end_time - start_time, 1)}s",
                "success": True
            },
            "Spam Info": {
                "Spam Successful": results["thanhcong"],
                "Spam Failed": results["thatbai"]
            },
            "User Info": {
                "Account Level": acc_info.get("Account Level") if acc_info else 0,
                "Account Likes": acc_info.get("Account Likes") if acc_info else 0,
                "Account Name": acc_info.get("Account Name") if acc_info else "Unknown",
                "Account Region": acc_info.get("Account Region") if acc_info else server.upper(),
                "Account UID": acc_info.get("Account UID") if acc_info else uid
            }
        }
    })

if __name__ == "__main__":
    threading.Thread(target=run_get_token_periodically, daemon=True).start()
    app.run(host="0.0.0.0", port=5000, debug=True)