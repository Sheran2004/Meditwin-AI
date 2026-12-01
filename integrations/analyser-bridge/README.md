# MediTwin analyser bridge

A small program that runs on a PC in the lab, next to the analyser. It listens for the analyser's results (HL7 or ASTM), keeps them safely
on disk, and sends them to MediTwin over HTTPS. Results arrive in MediTwin as **unverified**: a technician still checks and releases them.

## Set up (about 20 minutes, with your analyser's engineer if you can)
1. In MediTwin: **Admin > Analysers > Add analyser**. Choose HL7 or ASTM (ask the analyser's vendor which one it speaks). Copy the key shown once into a file called `instrument.key`.
2. In MediTwin: open the analyser and fill in its **code map**: the analyser's own test codes (for example `WBC`, `HGB`) and which of your tests they mean.
3. On the bridge PC install Python 3.9 or newer. Copy `bridge.py` there. Check the connection:
   `python bridge.py --api-url https://api.yourlab.in/api/v1 --key-file instrument.key --selftest`
4. Point the analyser's **LIS / host output** at the bridge PC (its IP address and the port below), and make the sample barcode printed by MediTwin the sample ID the analyser reads.
5. Run it: `python bridge.py --api-url https://api.yourlab.in/api/v1 --key-file instrument.key --hl7-port 2575 --allow <analyser IP>` (or `--astm-port 2576`, or `--serial COM3 --baud 9600` for a serial cable; install `pyserial` for that).
6. Keep it running: on Windows, use Task Scheduler ("at startup") or NSSM to run it as a service.

## What to know
- **The sample number links everything.** The analyser must send the number printed on MediTwin's tube label (the accession number, such as `LAB-261110-0007`) as the sample ID. Results for a sample that has not been scanned at the bench yet are held in the **analyser inbox** until someone confirms the sample.
- Patient names/IDs the analyser sends are removed on the bridge PC before anything is saved or sent.
- If the internet is down, results wait in the `spool` folder and are sent when it returns. Never delete that folder while messages are in `spool/pending`.
- Messages MediTwin refuses as malformed go to `spool/rejected` with a `.why.txt` note.
- **Tested** with simulated analysers (HL7 over TCP, ASTM over TCP, ASTM framing and checksums). **Not tested** with real hardware or a real serial cable. Do a supervised trial with your analyser (analyser vendor present) before relying on it, and compare the first results with the analyser's own printout.
- Every analyser brand has its own habits (field positions, test codes, how it numbers samples). Expect to adjust the code map, and possibly ask the vendor for the LIS interface specification.
