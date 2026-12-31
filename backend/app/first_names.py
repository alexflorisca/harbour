"""Common first names, so a name the local model calls an organisation or a thing ("ORG: Sarah") is read as the
person it is. Not exhaustive: names the model labels correctly don't need to be here."""

FIRST_NAMES = frozenset("""
aaron abby abdul abigail adam adrian aisha alan alex alexander alexandra ali alice alison amanda amber amelia amir
amy andrea andrew andy angela ann anna anne annie anthony antonio archie arthur ashley ava barbara ben benjamin beth
bethany bill bob brian bruce carl carla carlos carol caroline catherine charlie charles charlotte chloe chris
christina christine christopher claire clare colin craig daisy dan daniel danny darren dave david dawn dean debbie
deborah dennis derek diana diane dominic donna douglas dylan ed eddie edward eleanor elizabeth ella ellie emily emma
eric erin ethan eve evie fatima fiona francesca freddie freya gary gavin gemma george georgia gill gillian graham
greg hannah harriet harry harvey heather helen henry holly ian imogen isaac isabel isabella isla jack jackie jacob
jake james jamie jan jane janet jason jay jean jeff jen jennifer jenny jeremy jess jessica jill jim jo joan joanna
joanne joe john jon jonathan jordan jose joseph josh joshua jude julia julie justin karen kate katherine kathryn katie
keith kelly ken kerry kevin kim kirsty laura lauren leah lee leo lewis liam lily linda lisa liz lizzie logan louis
louise lucy luke lydia maddie maria marie mark martin mary matt matthew max megan mel melanie mia michael michelle
mike mohammed molly muhammad nadia naomi natalie nathan neil nick nicola nicole nigel noah oliver olivia oscar owen
pam paul paula pete peter phil philip phoebe poppy priya rachel raj ravi rebecca richard rob robert robin rory rosie
ross ruby russell ruth ryan sally sam samantha samuel sandra sara sarah scott sean shaun sharon simon sophie stacey
steph stephanie stephen steve steven stuart sue susan suzanne tara ted theo thomas tim timothy toby tom tommy tony
tracy vicky victoria will william yasmin zara zoe mum dad mom nan nana grandma grandad granny
""".split())

# Names that are also everyday words, trusted only away from the start of a sentence: "Will you…", "Mark the date".
ALSO_WORDS = frozenset("will may mark bill grace rose joy hope june april art pat sue ray jack frank faith dawn "
                       "summer robin holly amber ruby max ken".split())
