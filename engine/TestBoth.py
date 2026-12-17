import accounts,sys,subprocess
if input('將透過訂閱 CLI 各送一次簡短測試，會用到額度。確認已關閉額外點數後輸入 YES：').strip()!='YES':sys.exit()
for p,model,name in [('o','','Codex'),('g','gemini-4-neon-xhigh','Gemini')]:
    print(name,'測試中…',flush=True)
    try:
        answer=accounts.invoke(p,model,'請只回答 DUO_OK',lambda event:None)
        print(name,'PASS' if 'DUO_OK' in answer else '收到回覆，格式不符')
    except ValueError as e:print(name,str(e))
    except subprocess.TimeoutExpired:print(name,'逾時')
    except Exception as e:print(name,type(e).__name__)
