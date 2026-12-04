# Colab free tier: what the research lane may do (read 04.12.2026)

Source: https://research.google.com/colaboratory/faq.html ("Which activities are restricted in Colab?", "How long can notebooks run
in Colab?", "Why does my Colab runtime keep terminating prematurely?"), read in full on 04.12.2026. Quotas are not published and change.

What the page says, in short:

- Free-tier notebooks run at most 12 hours "depending on availability and your usage patterns"; idle runtimes time out; GPU type,
  quota and lifetime vary over time and are not guaranteed. Colab "prioritizes interactive compute".
- Disallowed on every managed runtime: file hosting or web services, torrents, remote proxies, cryptocurrency mining, denial of service,
  password cracking, multiple accounts to get around limits, deepfakes, containerisation to get around anti-abuse policies.
- Disallowed on the free tier without a positive compute-unit balance (and may be ended at any time): remote control such as SSH shells or
  remote desktops, bypassing the notebook UI to interact mainly through a web UI, chess training, distributed computing workers.

What follows for Vyvy:

1. **Interactive notebooks are always fine.** The controller prepares `research/notebooks/<task>.ipynb` for GPU tasks that Kaggle cannot take
   now (same commit, same arguments as the Kaggle kernel). A person opens it, picks a T4 and runs all cells. Nothing starts it unattended,
   nothing keeps it alive, no keepalive script, no credential is typed into it.
2. **Unattended start is not clearly settled.** The product loop starts its 1.5B training through the official Colab CLI with application
   default credentials (`train-colab.yml`, owner decision before 04.12.2026). That is not on the list of prohibited activities, but it is
   not interactive either, and Colab may end such a session without notice. The loop keeps it as it is (owner decision of 04.12.2026:
   Colab stays); a failed or ended run is handled by the loop's own retry and "waits for a fix" rules. The **research lane never starts
   Colab by itself**.
3. **Unknown stays unknown.** The resource manager (`tools/cloud_resources.py`) records the Colab quota as unknown. No Colab hours are
   ever counted as available, and no research GPU task waits for Colab.
4. No second account, no keepalive, no way around a refusal: if Colab gives no GPU, the task goes to Kaggle or the next CPU task.
