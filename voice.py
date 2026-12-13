import speech_recognition as sr
import pyttsx3
from query import ask

recognizer = sr.Recognizer()
speaker = pyttsx3.init()


def listen():
    with sr.Microphone() as source:
        print("Listening...")
        recognizer.adjust_for_ambient_noise(source, duration=0.5)
        audio = recognizer.listen(source)
        try:
            return recognizer.recognize_google(audio)
        except sr.UnknownValueError:
            print("Sorry, didn't catch that.")
            return None
        except sr.RequestError as e:
            print(f"Speech recognition service error: {e}")
            return None


def speak(text):
    speaker.say(text)
    speaker.runAndWait()


if __name__ == "__main__":
    print("Jarvis voice mode active. Say 'quit' to exit.")
    while True:
        question = listen()
        if question:
            print("You asked:", question)
            if question.lower().strip() == "quit":
                break
            answer = ask(question)
            print("Answer:", answer)
            speak(answer)