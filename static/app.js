const loc=document.querySelector('[name=location]'),map=document.getElementById('map');
if(loc&&map)loc.addEventListener('input',()=>{map.href='https://www.openstreetmap.org/search?query='+encodeURIComponent(loc.value+', '+document.querySelector('[name=city]').value)});
document.querySelectorAll('form[action*="/delete/"]').forEach(f=>f.addEventListener('submit',e=>{if(!confirm('Delete this user permanently?'))e.preventDefault()}));
