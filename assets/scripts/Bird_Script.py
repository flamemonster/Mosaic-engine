def on_keydown(key):
    if key == 'space':
        self.rotation = 30
        
        after(0.1, revert)
        
def revert():
    self.rotation = 0