"""File lasciato vuoto intenzionalmente.

Conteneva i test per un redirect applicativo da giemme76.com verso
pollytico.it, aggiunto quando si pensava di rendere pollytico.it il
dominio servito direttamente da questa app. Il piano di hosting ha un
limite di addon domain già raggiunto, quindi si è optato per un
redirect lato DNS/OVH (pollytico.it -> giemme76.com/pollytico/) invece
che lato applicazione: il middleware corrispondente è stato rimosso da
pollhub/api/main.py, perché nella direzione opposta avrebbe creato un
loop di redirect infinito col redirect configurato su OVH.
"""

from __future__ import annotations
