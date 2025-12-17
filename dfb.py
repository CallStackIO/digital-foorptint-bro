from instagrapi import Client
import instagrapi
from instagrapi.exceptions import PleaseWaitFewMinutes, TwoFactorRequired, BadPassword, UnknownError, PrivateError, LoginRequired, MediaNotFound
import configparser, os, json, time, traceback, halo
from argparse import ArgumentParser
import spinner

import instagrapi.types

liked_comments_path = ""
liked_posts_path = ""
creds_path = ""
username = ""
password = ""
f2a_seed = ""

cl: Client = None

class bcolors:
    HEADER = '\033[95m'
    OKBLUE = '\033[94m'
    OKCYAN = '\033[96m'
    OKGREEN = '\033[92m'
    WARNING = '\033[93m'
    FAIL = '\033[91m'
    ENDC = '\033[0m'
    BOLD = '\033[1m'
    UNDERLINE = '\033[4m'


def log_info(msg: str):
    print(f"{bcolors.BOLD}[{bcolors.OKCYAN}INFO{bcolors.ENDC}{bcolors.BOLD}]{bcolors.ENDC} {msg}{bcolors.ENDC}")

def log_warn(msg: str):
    print(f"{bcolors.BOLD}[{bcolors.WARNING}WARN{bcolors.ENDC}{bcolors.BOLD}]{bcolors.ENDC} {msg}{bcolors.ENDC}")

def log_err(msg: str):
    print(f"{bcolors.BOLD}[{bcolors.FAIL}ERROR{bcolors.ENDC}{bcolors.BOLD}]{bcolors.ENDC} {msg}{bcolors.ENDC}")

def log_good(msg: str):
    print(f"{bcolors.BOLD}[{bcolors.OKGREEN}OK{bcolors.ENDC}{bcolors.BOLD}]{bcolors.ENDC}{bcolors.OKGREEN} {msg}{bcolors.ENDC}")

def get_exception_traceback(e: Exception):
    return "".join(traceback.format_exception(type(e), e, e.__traceback__))

def do_waits(s):
    log_info(f"Sleeping for {s} seconds.")
    time.sleep(s)

def do_waitm(m):
    log_info(f"Sleeping for {m} minutes.")
    time.sleep(m * 60)

def read_creds():
    global username
    global password
    global f2a_seed

    creds_txt = ""
    try:
        with open(creds_path, "r") as f:
            creds_txt = f.read()
    except:
        log_err("Could not open credentials file.")
        exit(1)

    config = configparser.ConfigParser(interpolation=None)
    config.read_string(creds_txt)
    try:
        username = config.get("DEFAULT", "username")
        password = config.get("DEFAULT", "password")
        f2a_seed = config.get("DEFAULT", "f2a_seed", fallback=None)
    except configparser.NoOptionError:
        log_err("Invalid config file. Needs at least a username and password.")
        exit(1)
    log_good("Read credentials OK.")

def fix_client():
    global cl
    if os.path.exists("settings.json"):
        log_info("Loading settings.json.")
        try:
            cl.load_settings("settings.json")
        except:
            log_err("Error loading settings.json. This is likely a problem that can be fixed by deleting settings.json.")
            exit(1)

    

def try_reauth():
    global cl
    log_good("Attempting to reauthenticate.")
    if f2a_seed:
        log_info("Reauthenticating with 2FA.")
        f2a_code = cl.totp_generate_code(f2a_seed)
        try:
            cl.login(username, password, verification_code=f2a_code)
        except PrivateError as e:
            log_err("Could not reauthenticate with 2FA.")
            log_err(get_exception_traceback(e))
            exit(1)
    else:
        log_info("Reauthenticating with username and password.")
        try:
            ret = cl.relogin()
            if not ret:
                log_err("relogin returned false. I don't know what that means.")
                exit(1)
        except PrivateError as e:
            log_err("Could not reauthenticate with password.")
            log_err(get_exception_traceback(e))
            exit(1)
    log_good("Reauthenticated OK.")
    

def try_auth():
    global cl
    if f2a_seed:
        log_info("Authenticating with 2FA.")
        f2a_code = cl.totp_generate_code(f2a_seed)
        try:
            cl.login(username, password, verification_code=f2a_code)
        except UnknownError:
            print("Either the 2FA seed that was provided is wrong or the username provided does not exist.")
            exit(1)
        except BadPassword:
            print("Incorrect password.")
            exit(1)
    else:
        log_info("Authenticating with username and password.")
        try:
            cl.login(username, password)
        except UnknownError:
            print("The username does not exist.")
            exit(1)
        except BadPassword:
            print("Incorrect password.")
            exit(1)
        except TwoFactorRequired:
            print("Two factor authentication is required but no seed was provided in the config file.")
            exit(1)
    log_good("Authentication successful.")
    if not os.path.exists("settings.json"):
        log_info("Saving settings to settings.json.")
        cl.dump_settings("settings.json")
    

def api_access(func):
    def wrapper_api_access(cl: Client, *args, **kwargs):
        while True:
            try:
                ret = func(cl, *args, **kwargs)
                return ret
            except UnknownError as e:
                log_warn("Unknown error occurred while accessing api. Printing traceback.")
                traceback_str = get_exception_traceback(e)
                log_warn(traceback_str)
                return None
            except PleaseWaitFewMinutes:
                log_info("Rate limit hit!")
                do_waitm(60)
            except LoginRequired:
                log_warn("The current session has expired!")
                try_reauth()
            except MediaNotFound as e:
                log_info("API access returned MediaNotFound.")
                raise e
    return wrapper_api_access 

@api_access
def media_id_from_url(cl: Client, url):
    return cl.media_id(cl.media_pk_from_url(url))

@api_access
def media_comments(cl: Client, post_id, count):
    return cl.media_comments(post_id, count)

@api_access
def comment_unlike(cl: Client, pk):
    return cl.comment_unlike(pk)


def delete_all_comment_likes(cl: Client, liked_comments_filepath):
    comment_post_list = set() # list of urls of posts with comments we've liked
    try:
        with open(liked_comments_path, "r") as f:
            liked_comments_json = json.load(f)
    except:
        log_err("Unable to open liked_comments.json file.")
        exit(1)
    for comment in liked_comments_json['likes_comment_likes']:
        comment_post_list.add(comment['string_list_data'][0]['href'])

    log_info(f"Read {len(comment_post_list)} posts from liked_comments.json.")    
    # Now use the api to pull all the comments from each video and find the pk of the comment and unlike it
    log_good("Collecting comments...")
    log_info("This may take a while depending on the size of liked_comments.json")
    # Public api calls are less rate limited, so do these first
    comment_list: list[instagrapi.types.Comment] = []

    with halo.Halo(text="Comments found: 0") as sp:
        comments_found = 0
        for post_url in comment_post_list:
            try:
                post_id = media_id_from_url(cl, post_url)
                comments_chunk = media_comments(cl, post_id, 100)
                for comment in comments_chunk:
                    if comment.has_liked:
                        comment_list.append(comment)
                        comments_found += 1
                        sp.text = f"Comments found: {comments_found}"
            except MediaNotFound:
                log_info(f"Found removed post: {post_url}")
            except Exception as e:
                log_warn(get_exception_traceback(e))
                log_warn(f"Could not proccess post: {post_url}")

    log_good(f"{len(comment_list)} comments found.")
    log_good("Unliking comments...")
    unlike_count = 0
    for comment in comment_list:
        try:
            if comment_unlike(cl, comment.pk):
                log_info(f"Unliked: \" {comment.text if comment.text else "[empty]"} \" by {comment.user.username}")
                unlike_count += 1
            else:
                log_warn("comment_unlike returned false. I dont know what this means.")
        except Exception as e:
            log_warn("Unhandled exception while accessing API.")
            print(get_exception_traceback(e))

    log_good(f"Done. {unlike_count}/{len(comment_list)} comments unliked.")
    

            
        


def main():
    parser = ArgumentParser(prog="Digital Foorprint Bro 💀",\
                            description="A tool to mass delete your activity on instagram.")
    
    parser.add_argument("-fc", "--liked-comments", help="Filepath to liked_comments.json", metavar="liked_comments.json")
    parser.add_argument("CREDS_FILE", help="Filepath to the account credentials to be used.", metavar="CREDS_FILE")
    args = parser.parse_args()
    global creds_path
    creds_path = args.CREDS_FILE
    global liked_comments_path
    liked_comments_path = args.liked_comments

    global cl
    cl = Client()
    read_creds()
    fix_client()
    try_auth()
    delete_all_comment_likes(cl, creds_path)



if __name__ == "__main__":
    main()