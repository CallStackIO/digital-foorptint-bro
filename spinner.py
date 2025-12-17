import threading
import sys
import time

class Spinner:
    speed = 0.5

    def __init__(self, text=""):
        self.spinner_generator = self.get_spinning_cursor()
        self.busy = False
        self.text = text

    def get_spinning_cursor(self):
        while True:
            for c in '|/—\\':
                yield c
    
    def spinner_thread(self):
        while self.busy:
            sys.stdout.write(self.text)
            sys.stdout.write(next(self.spinner_generator))
            sys.stdout.flush()
            sys.stdout.write("\r")
            time.sleep(self.speed)
            sys.stdout.flush()

    def set_text(self, text):
        self.text = text

    def __enter__(self):
        self.busy = True
        threading.Thread(target=self.spinner_thread).start()
        return self
    
    def __exit__(self, type, value, tb):
        self.busy = False
        if type is not None:
            return False



def main():
    with Spinner() as sp:
        time.sleep(3)

if __name__ == "__main__":
    main()